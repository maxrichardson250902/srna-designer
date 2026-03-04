"""
pipeline.py – Core sRNA designer logic
=======================================
1. Fetch target gene sequence from NCBI (or parse FASTA)
2. Extract 60 bp reporter: 30 bp upstream of ATG + 30 bp downstream of ATG
3. Find the SD sequence within the reporter region
4. Generate 24-mer sliding window candidates (reverse complement) across the
   reporter, prioritising SD overlap
5. Score each with IntaRNA → filter by energy thresholds
6. BLAST top candidates → check for off-target hits
7. Output: reporter 60-mer + best sRNA 24-mer (both ready for GG assembly)
"""

import csv
import io
import os
import re
import json
import subprocess
import tempfile
import logging
from typing import Callable, Optional

from Bio import Entrez, SeqIO
from Bio.Seq import Seq
from Bio.SeqRecord import SeqRecord
from Bio.Blast import NCBIWWW, NCBIXML

logger = logging.getLogger(__name__)

Entrez.email = os.environ.get("ENTREZ_EMAIL", "your-email@example.com")
Entrez.api_key = os.environ.get("ENTREZ_API_KEY", "")

# ── Shine-Dalgarno motifs (5'→3' on mRNA), longest first ─────────────────
SD_MOTIFS = [
    "AAGGAG",
    "AGGAGG",
    "AGGAG",
    "AAGGA",
    "GGAGG",
    "AGGA",
    "GAGG",
    "GGAG",
]

# ── IntaRNA quality thresholds (user-defined) ─────────────────────────────
ENERGY_IDEAL = -35.0      # kcal/mol – strong binder
ENERGY_ACCEPTABLE = -33.0  # kcal/mol – minimum acceptable
ED_IDEAL = 5.0            # kcal/mol – unfolding penalty, lower is better
ED_ACCEPTABLE = 6.0


# ═══════════════════════════════════════════════════════════════════════════
# 1. Sequence fetching
# ═══════════════════════════════════════════════════════════════════════════

def fetch_sequence_from_ncbi(identifier, input_type, organism=""):
    if input_type == "accession":
        handle = Entrez.efetch(db="nucleotide", id=identifier, rettype="fasta", retmode="text")
        record = SeqIO.read(handle, "fasta")
        handle.close()
        return record

    query = f"{identifier}[Gene] AND {organism}[Organism]" if organism else f"{identifier}[Gene]"
    handle = Entrez.esearch(db="gene", term=query, retmax=5)
    search = Entrez.read(handle)
    handle.close()

    if not search["IdList"]:
        raise ValueError(f"No NCBI gene records found for '{identifier}'" +
                         (f" in organism '{organism}'" if organism else ""))

    gene_id = search["IdList"][0]
    handle = Entrez.elink(dbfrom="gene", db="nucleotide", id=gene_id,
                          linkname="gene_nuccore_refseqgene")
    links = Entrez.read(handle)
    handle.close()

    nuc_ids = []
    for ls in links:
        for ldb in ls.get("LinkSetDb", []):
            for lnk in ldb.get("Link", []):
                nuc_ids.append(lnk["Id"])

    if not nuc_ids:
        term = (f"{identifier}[Gene] AND {organism}[Organism] AND refseq[filter]"
                if organism else f"{identifier}[Gene]")
        handle = Entrez.esearch(db="nucleotide", term=term, retmax=3)
        s2 = Entrez.read(handle)
        handle.close()
        nuc_ids = s2.get("IdList", [])

    if not nuc_ids:
        raise ValueError(f"Could not find nucleotide sequence for gene '{identifier}'")

    handle = Entrez.efetch(db="nucleotide", id=nuc_ids[0], rettype="fasta", retmode="text")
    record = SeqIO.read(handle, "fasta")
    handle.close()
    return record


def parse_fasta_input(text):
    lines = text.strip().splitlines()
    header, seq_lines = "", []
    for line in lines:
        line = line.strip()
        if line.startswith(">"):
            header = line[1:].strip()
        elif line:
            seq_lines.append(re.sub(r"[^A-Za-z]", "", line))
    sequence = "".join(seq_lines).upper().replace("U", "T")
    if not sequence:
        raise ValueError("No valid sequence found in input")
    return header, sequence


def get_organism_from_accession(record):
    return record.description.split(",")[0] if record.description else "unknown"


# ═══════════════════════════════════════════════════════════════════════════
# 2. Reporter region (60 bp) + SD detection
# ═══════════════════════════════════════════════════════════════════════════

def extract_reporter_and_find_sd(sequence):
    """
    Find the start codon → extract 30 bp upstream + 30 bp downstream = 60 bp
    reporter → locate SD within the upstream half.
    """
    seq = sequence.upper().replace("U", "T")

    atg_pos = -1
    for codon in ["ATG", "GTG", "TTG"]:
        pos = seq.find(codon)
        if pos != -1 and (atg_pos == -1 or pos < atg_pos):
            atg_pos = pos
    if atg_pos == -1:
        raise ValueError("No start codon (ATG/GTG/TTG) found in sequence")

    reporter_start = max(0, atg_pos - 30)
    reporter_end = min(len(seq), atg_pos + 30)
    reporter_seq = seq[reporter_start:reporter_end]
    actual_upstream = atg_pos - reporter_start

    # Search for SD in upstream portion
    upstream_in_reporter = reporter_seq[:actual_upstream]
    best_motif, best_pos, best_len = None, -1, 0
    for motif in SD_MOTIFS:
        idx = upstream_in_reporter.rfind(motif)
        if idx != -1 and len(motif) > best_len:
            best_motif, best_pos, best_len = motif, idx, len(motif)

    if best_motif is None:
        logger.warning("No canonical SD found; estimating ~8 nt upstream of ATG")
        est = max(0, actual_upstream - 10)
        best_motif = upstream_in_reporter[est:est + 6] or "AGGAGG"
        best_pos = est

    return {
        "start_codon_pos": atg_pos,
        "start_codon": seq[atg_pos:atg_pos + 3],
        "reporter_seq": reporter_seq,
        "reporter_start": reporter_start,
        "reporter_end": reporter_end,
        "reporter_length": len(reporter_seq),
        "sd_sequence": best_motif,
        "sd_pos_in_reporter": best_pos,
        "sd_start_abs": reporter_start + best_pos,
        "atg_pos_in_reporter": actual_upstream,
    }


# ═══════════════════════════════════════════════════════════════════════════
# 3. Candidate sRNA generation (within the 60 bp reporter)
# ═══════════════════════════════════════════════════════════════════════════

def reverse_complement(seq):
    return str(Seq(seq).reverse_complement())

def dna_to_rna(seq):
    return seq.upper().replace("T", "U")

def generate_candidate_srnas(reporter_info, srna_length=24):
    reporter = reporter_info["reporter_seq"]
    sd_start = reporter_info["sd_pos_in_reporter"]
    sd_end = sd_start + len(reporter_info["sd_sequence"])

    candidates = []
    for i in range(len(reporter) - srna_length + 1):
        window = reporter[i : i + srna_length]
        rc = reverse_complement(window)
        srna_rna = dna_to_rna(rc)

        win_start, win_end = i, i + srna_length
        sd_overlap = max(0, min(win_end, sd_end) - max(win_start, sd_start))

        candidates.append({
            "id": f"sRNA_{i:03d}",
            "index": i,
            "window_start": i,
            "window_end": i + srna_length,
            "target_segment": window,
            "srna_seq": srna_rna,
            "srna_dna": rc,
            "sd_overlap_bp": sd_overlap,
            "covers_sd": sd_overlap >= 4,
        })
    return candidates


# ═══════════════════════════════════════════════════════════════════════════
# 4. IntaRNA batch scoring
# ═══════════════════════════════════════════════════════════════════════════

def run_intarna_batch(candidates, reporter_seq, progress_cb=None, mode="H", threads=2):
    target_rna = dna_to_rna(reporter_seq)
    total = len(candidates)
    results = []

    with tempfile.NamedTemporaryFile(mode="w", suffix=".fa", delete=False, prefix="srna_q_") as qf:
        for c in candidates:
            qf.write(f">{c['id']}\n{c['srna_seq']}\n")
        query_fa = qf.name

    with tempfile.NamedTemporaryFile(mode="w", suffix=".fa", delete=False, prefix="srna_t_") as tf:
        tf.write(f">reporter\n{target_rna}\n")
        target_fa = tf.name

    try:
        cmd = ["IntaRNA", "-q", query_fa, "-t", target_fa,
               f"--mode={mode}", "--outMode=C", "--outSep=;",
               f"--threads={threads}", "--outOverlap=B"]
        logger.info(f"IntaRNA batch: {total} candidates vs {len(reporter_seq)} nt reporter")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)

        if proc.returncode == 0 and proc.stdout.strip():
            lines = proc.stdout.strip().splitlines()
            if len(lines) >= 2:
                header = lines[0].split(";")
                for row in lines[1:]:
                    vals = row.split(";")
                    if len(vals) != len(header):
                        continue
                    d = dict(zip(header, vals))
                    results.append({
                        "id": d.get("id1", ""),
                        "energy": _sf(d.get("E")),
                        "E_hybrid": _sf(d.get("Ehybrid")),
                        "ED1_sRNA_unfold": _sf(d.get("ED1")),
                        "ED2_target_unfold": _sf(d.get("ED2")),
                        "subseq1": d.get("subseq1", ""),
                        "subseq2": d.get("subseq2", ""),
                        "hybridDB": d.get("hybridDB", ""),
                        "start1": d.get("start1", ""),
                        "end1": d.get("end1", ""),
                        "start2": d.get("start2", ""),
                        "end2": d.get("end2", ""),
                    })
                    if progress_cb:
                        progress_cb(int(len(results) / total * 100))
        else:
            raise RuntimeError("Batch failed")
    except Exception:
        logger.info("Falling back to sequential IntaRNA …")
        results = []
        for i, c in enumerate(candidates):
            results.append(_run_single(c["srna_seq"], target_rna, c["id"], mode))
            if progress_cb:
                progress_cb(int((i + 1) / total * 100))
    finally:
        os.unlink(query_fa)
        os.unlink(target_fa)

    # Merge candidate metadata
    cm = {c["id"]: c for c in candidates}
    for r in results:
        c = cm.get(r["id"], {})
        for k in ("window_start", "window_end", "target_segment", "srna_dna",
                   "sd_overlap_bp", "covers_sd"):
            r.setdefault(k, c.get(k))
        r.setdefault("srna_seq", c.get("srna_seq"))

    return results


def _run_single(query, target, cid, mode="H"):
    cmd = ["IntaRNA", "-q", query, "-t", target,
           f"--mode={mode}", "--outMode=C", "--outSep=;", "--outOverlap=B"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0 or not proc.stdout.strip():
            return {"id": cid, "energy": 0.0, "error": proc.stderr[:200]}
        lines = proc.stdout.strip().splitlines()
        if len(lines) < 2:
            return {"id": cid, "energy": 0.0, "error": "No interaction"}
        h = lines[0].split(";")
        v = lines[1].split(";")
        d = dict(zip(h, v))
        return {
            "id": cid, "energy": _sf(d.get("E")), "E_hybrid": _sf(d.get("Ehybrid")),
            "ED1_sRNA_unfold": _sf(d.get("ED1")), "ED2_target_unfold": _sf(d.get("ED2")),
            "subseq1": d.get("subseq1", ""), "subseq2": d.get("subseq2", ""),
            "hybridDB": d.get("hybridDB", ""),
        }
    except Exception as e:
        return {"id": cid, "energy": 0.0, "error": str(e)}


def _sf(val, default=0.0):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


# ═══════════════════════════════════════════════════════════════════════════
# 5. Ranking with quality criteria
# ═══════════════════════════════════════════════════════════════════════════

def rank_and_filter(results):
    """
    Thresholds:
      - Energy ≤ -33 kcal/mol (ideal ≤ -35)
      - ED total < 5-6 (lower = better)
      - Must overlap SD ≥ 4 bp
    Sorts: SD-covering → energy (most negative) → lowest ED
    """
    for r in results:
        e = r.get("energy", 0)
        ed = abs(r.get("ED1_sRNA_unfold", 0)) + abs(r.get("ED2_target_unfold", 0))
        r["ed_total"] = round(ed, 2)
        r["passes_energy"] = e <= ENERGY_ACCEPTABLE
        r["ideal_energy"] = e <= ENERGY_IDEAL
        r["passes_ed"] = ed <= ED_ACCEPTABLE
        r["ideal_ed"] = ed <= ED_IDEAL

        if r.get("covers_sd") and r["ideal_energy"] and r["ideal_ed"]:
            r["tier"] = "excellent"
        elif r.get("covers_sd") and r["passes_energy"] and r["passes_ed"]:
            r["tier"] = "good"
        elif r.get("covers_sd") and r["passes_energy"]:
            r["tier"] = "acceptable"
        elif r["passes_energy"]:
            r["tier"] = "weak_sd"
        else:
            r["tier"] = "fail"

    ranked = sorted(results, key=lambda r: (
        0 if r.get("covers_sd") else 1,
        r.get("energy", 0),
        r.get("ed_total", 99),
    ))
    for i, r in enumerate(ranked):
        r["rank"] = i + 1
    return ranked


# ═══════════════════════════════════════════════════════════════════════════
# 6. BLAST off-target check
# ═══════════════════════════════════════════════════════════════════════════

def blast_candidates(top_candidates, organism, local_db=""):
    blast_db = local_db or os.environ.get("BLAST_DB", "")
    output = {}

    for cand in top_candidates:
        cid = cand["id"]
        seq_dna = cand.get("srna_dna") or cand.get("srna_seq", "").replace("U", "T")
        if not seq_dna:
            output[cid] = {"hits": [], "off_target_risk": "unknown"}
            continue

        try:
            hits = _blast_local(seq_dna, blast_db, cid) if blast_db else \
                   _blast_remote(seq_dna, organism, cid)

            full_hits = [h for h in hits
                         if h.get("identity_pct", 0) >= 90
                         and (h.get("length", 0) / max(len(seq_dna), 1)) * 100 >= 80]

            risk = "low" if len(full_hits) <= 1 else "medium" if len(full_hits) <= 3 else "high"
            output[cid] = {"hits": hits[:20], "total_hits": len(hits),
                           "high_identity_hits": len(full_hits), "off_target_risk": risk}
        except Exception as e:
            logger.error(f"BLAST failed for {cid}: {e}")
            output[cid] = {"hits": [], "off_target_risk": "error", "error": str(e)}

    return output


def _blast_local(seq_dna, db_path, cid):
    with tempfile.NamedTemporaryFile(mode="w", suffix=".fa", delete=False) as f:
        f.write(f">{cid}\n{seq_dna}\n")
        qf = f.name
    try:
        cmd = ["blastn", "-query", qf, "-db", db_path,
               "-outfmt", "6 sseqid sstart send pident length mismatch evalue bitscore stitle",
               "-evalue", "10", "-word_size", "7", "-task", "blastn-short",
               "-num_threads", "2", "-max_target_seqs", "20"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        hits = []
        for line in r.stdout.strip().splitlines():
            fs = line.split("\t")
            if len(fs) >= 8:
                hits.append({"subject_id": fs[0], "start": int(fs[1]), "end": int(fs[2]),
                             "identity_pct": float(fs[3]), "length": int(fs[4]),
                             "mismatches": int(fs[5]), "evalue": float(fs[6]),
                             "bitscore": float(fs[7]), "title": fs[8] if len(fs) > 8 else ""})
        return hits
    finally:
        os.unlink(qf)


def _blast_remote(seq_dna, organism, cid):
    logger.info(f"Remote BLAST: {cid} vs {organism}")
    handle = NCBIWWW.qblast("blastn", "nt", seq_dna,
                            entrez_query=f"{organism}[Organism]" if organism else "",
                            word_size=7, expect=10, hitlist_size=20, megablast=False)
    records = NCBIXML.parse(handle)
    hits = []
    for rec in records:
        for aln in rec.alignments:
            for hsp in aln.hsps:
                hits.append({
                    "subject_id": aln.accession, "title": aln.title[:200],
                    "length": hsp.align_length,
                    "identity_pct": round(hsp.identities / hsp.align_length * 100, 1) if hsp.align_length else 0,
                    "evalue": hsp.expect, "bitscore": hsp.score,
                    "start": hsp.sbjct_start, "end": hsp.sbjct_end,
                    "mismatches": hsp.align_length - hsp.identities if hsp.align_length else 0,
                })
    return hits


# ═══════════════════════════════════════════════════════════════════════════
# 7. Output: reporter 60-mer + sRNA 24-mer + CSV
# ═══════════════════════════════════════════════════════════════════════════

def format_output(reporter_info, ranked_results, blast_data,
                  gene_name="", organism="", top_n=3):
    reporter = reporter_info["reporter_seq"]
    top = ranked_results[:top_n]
    candidates_out = []

    for r in top:
        cid = r["id"]
        bd = blast_data.get(cid, {})
        candidates_out.append({
            "rank": r["rank"], "id": cid,
            "srna_rna": r.get("srna_seq", ""),
            "srna_dna": r.get("srna_dna", ""),
            "target_segment": r.get("target_segment", ""),
            "window_start": r.get("window_start"),
            "window_end": r.get("window_end"),
            "sd_overlap_bp": r.get("sd_overlap_bp", 0),
            "energy": r.get("energy"), "E_hybrid": r.get("E_hybrid"),
            "ED1_sRNA_unfold": r.get("ED1_sRNA_unfold"),
            "ED2_target_unfold": r.get("ED2_target_unfold"),
            "ed_total": r.get("ed_total"), "tier": r.get("tier"),
            "off_target_risk": bd.get("off_target_risk", "unknown"),
            "blast_total_hits": bd.get("total_hits", 0),
            "blast_high_id_hits": bd.get("high_identity_hits", 0),
            "blast_hits": bd.get("hits", [])[:5],
            "kld_primers": generate_kld_primers(r.get("srna_dna", "")),
        })

    return {
        "gene_name": gene_name, "organism": organism,
        "reporter_60mer": reporter,
        "reporter_start": reporter_info["reporter_start"],
        "reporter_end": reporter_info["reporter_end"],
        "sd_sequence": reporter_info["sd_sequence"],
        "sd_pos_in_reporter": reporter_info["sd_pos_in_reporter"],
        "start_codon": reporter_info["start_codon"],
        "atg_pos_in_reporter": reporter_info["atg_pos_in_reporter"],
        "candidates": candidates_out,
        "csv_text": _build_csv(ranked_results, blast_data),
        "total_tested": len(ranked_results),
    }


# ═══════════════════════════════════════════════════════════════════════════
# 8. KLD cloning primer generation (SapI overhangs → storage vector → reporter)
# ═══════════════════════════════════════════════════════════════════════════

# Forward primer: [sRNA 24-mer] + tail with SapI site
# 5' N24 TTTtGAAGAGCAGACCTCTAGGGCGGCG 3'
#          ^^^                          SapI overhang (TTT)
#              ^^^^^^                   SapI recognition (GAAGAG)
KLD_FWD_TAIL = "TTTtGAAGAGCAGACCTCTAGGGCGGCG"

# Reverse primer: fixed – anneals to vector backbone for inverse PCR
# 5' TACcGAAGAGCGCACACTGGATTCTCACCAATAAAAAACG 3'
#    ^^^                                        SapI overhang (TAC)
#        ^^^^^^                                 SapI recognition (GAAGAG)
KLD_REV_PRIMER = "TACcGAAGAGCGCACACTGGATTCTCACCAATAAAAAACG"


def generate_kld_primers(srna_dna: str) -> dict:
    """
    Generate the forward and reverse primers for inverse PCR + KLD
    into the storage vector.

    Forward = sRNA 24-mer + SapI tail
    Reverse = fixed sequence (anneals to vector backbone)

    After KLD into storage vector, SapI digestion releases the sRNA
    cassette with compatible overhangs (TTT / TAC) for Golden Gate
    into the reporter plasmid.
    """
    fwd = srna_dna.upper() + KLD_FWD_TAIL
    rev = KLD_REV_PRIMER

    return {
        "fwd_primer": fwd,
        "fwd_length": len(fwd.replace("t", "T")),  # total nt
        "fwd_srna_portion": srna_dna.upper(),
        "fwd_tail": KLD_FWD_TAIL,
        "rev_primer": rev,
        "rev_length": len(rev.replace("c", "C")),
        "sapI_overhang_fwd": "TTT",
        "sapI_overhang_rev": "TAC",
        "notes": (
            "Lowercase bases (t/c) mark the SapI cut boundary. "
            "Forward: sRNA binds target, tail adds SapI site + vector overlap. "
            "Reverse: anneals to storage vector backbone for inverse PCR. "
            "After KLD, SapI digestion yields TTT/TAC overhangs for GG into reporter."
        ),
    }


def _build_csv(ranked, blast_data):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["rank", "id", "sRNA_RNA_5to3", "sRNA_DNA", "target_segment",
                "window_start", "window_end", "sd_overlap_bp", "covers_sd",
                "energy_kcal", "E_hybrid", "ED1_unfold", "ED2_unfold", "ED_total",
                "tier", "off_target_risk", "blast_high_id_hits",
                "KLD_fwd_primer", "KLD_rev_primer"])
    for r in ranked:
        bd = blast_data.get(r["id"], {})
        srna_dna = r.get("srna_dna", "")
        kld = generate_kld_primers(srna_dna) if srna_dna else {}
        w.writerow([r.get("rank"), r["id"], r.get("srna_seq"), srna_dna,
                     r.get("target_segment"), r.get("window_start"), r.get("window_end"),
                     r.get("sd_overlap_bp"), r.get("covers_sd"),
                     r.get("energy"), r.get("E_hybrid"),
                     r.get("ED1_sRNA_unfold"), r.get("ED2_target_unfold"),
                     r.get("ed_total"), r.get("tier"),
                     bd.get("off_target_risk", ""), bd.get("high_identity_hits", ""),
                     kld.get("fwd_primer", ""), kld.get("rev_primer", "")])
    return buf.getvalue()
