# sRNA Designer Pipeline

Automated antisense sRNA design. Input a bacterial gene target → get two sequences ready for Golden Gate assembly:

1. **Reporter 60-mer:** 30 bp upstream of start codon + 30 bp downstream (includes SD + translation initiation context → fuse to sfGFP for in vivo knockdown readout)
2. **sRNA 24-mer:** reverse complement targeting the SD region, scored by IntaRNA binding energy, filtered by off-target BLAST

---

## How it works

```
Input (gene name / accession / FASTA)
  │
  ├─ Fetch from NCBI or parse FASTA
  │
  ├─ Extract 60 bp reporter (30 up + ATG + 27 down)
  │
  ├─ Find Shine-Dalgarno motif in upstream region
  │
  ├─ Slide 24-mer window across reporter → reverse complement each = candidate sRNA
  │
  ├─ IntaRNA batch: score all candidates against reporter
  │     Thresholds:  E ≤ -33 kcal/mol (ideal ≤ -35)
  │                  ED total < 5-6 kcal/mol
  │                  Must overlap SD ≥ 4 bp
  │
  ├─ Rank → pick top 3
  │
  └─ BLAST each against source chromosome
        Good = 1 clean hit at target locus
        Bad  = many high-identity off-target hits
```

## Output

For each top candidate you get:
- **sRNA DNA sequence** (24 nt, ready to order / clone)
- **sRNA RNA sequence** (5'→3')
- **Reporter 60-mer** (same for all candidates of a given gene)
- IntaRNA metrics: total energy, hybridisation energy, ED1/ED2 unfolding
- Quality tier: EXCELLENT / GOOD / ACCEPTABLE / WEAK SD / FAIL
- BLAST off-target risk: LOW / MEDIUM / HIGH
- Full CSV of all candidates

## Quick start

```bash
# Set your NCBI email (required)
echo "ENTREZ_EMAIL=you@example.com" > .env

# Docker
docker compose up --build
# → http://localhost:5000

# Or bare metal
./scripts/setup.sh
source .venv/bin/activate && cd backend && python app.py
```

## Construct design

Your GG assembly vector takes two inserts:

| Insert | What | Source |
|---|---|---|
| Reporter | 60 bp from pipeline | 30 bp upstream of ATG → 30 bp downstream, fused to sfGFP |
| sRNA | 24 bp from pipeline | Reverse complement antisense, driven by your promoter (add later) |

The reporter recreates the native translation initiation region. When the sRNA binds and blocks the SD, sfGFP expression drops → quantifiable knockdown readout.

## Hardware

16 GB laptop: fine. Whole pipeline completes in seconds (IntaRNA heuristic mode on ~37 short candidates). The only slow part is remote BLAST if you don't build a local database.

Build a local BLAST DB for instant off-target checks:
```bash
./scripts/build_blast_db.sh GCF_000005845.2 ./blast_db   # E. coli K-12
# Then set BLAST_DB=./blast_db/GCF_000005845.2 in .env
```

## Files

```
backend/
  app.py              Flask API
  pipeline.py         Core logic (fetch, SD, candidates, IntaRNA, BLAST, ranking)
  requirements.txt    Python deps (flask, biopython)
scripts/
  setup.sh            Bare-metal installer
  build_blast_db.sh   Local BLAST DB builder
Dockerfile
docker-compose.yml         Laptop config (2 workers, 8GB cap)
docker-compose.i9.yml      Override for beefy machine
srna-designer-ui.jsx       React frontend
```
