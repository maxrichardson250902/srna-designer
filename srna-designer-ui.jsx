import { useState, useEffect, useRef, useCallback } from "react";

const API = window.location.hostname === "localhost" ? "http://localhost:5000" : "";

const C = {
  bg: "#0b0f19", s1: "#131a2b", s2: "#1a2338", border: "#243050",
  accent: "#00e5a0", a2: "#00b4d8", a3: "#7b61ff",
  warn: "#fbbf24", err: "#ef4444", ok: "#22c55e",
  text: "#e2e8f0", muted: "#7b8ba5", dim: "#3e4f6a",
};

const TIERS = {
  excellent:  { label: "EXCELLENT",  color: C.accent, icon: "★★★" },
  good:       { label: "GOOD",       color: C.a2,     icon: "★★" },
  acceptable: { label: "ACCEPTABLE", color: C.warn,   icon: "★" },
  weak_sd:    { label: "WEAK SD",    color: "#f97316", icon: "⚠" },
  fail:       { label: "FAIL",       color: C.err,    icon: "✕" },
};

const RISK_COLORS = { low: C.ok, medium: C.warn, high: C.err, unknown: C.dim, error: C.err };

const BASE_COL = { A: "#ff6b6b", T: "#4ecdc4", U: "#4ecdc4", G: "#ffd93d", C: "#6bcb77" };

// ── tiny helpers ─────────────────────────────────────────────────────────
const tag = (color, text) => (
  <span style={{ display: "inline-block", padding: "2px 10px", borderRadius: 20,
    fontSize: 11, fontWeight: 700, background: `${color}18`, color,
    border: `1px solid ${color}30`, marginRight: 6 }}>{text}</span>
);

const copyBtn = (text) => {
  const [copied, setCopied] = useState(false);
  return (
    <button onClick={() => { navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500); }}
      style={{ background: copied ? `${C.accent}30` : C.s2, border: `1px solid ${copied ? C.accent : C.border}`,
        borderRadius: 6, padding: "4px 12px", color: copied ? C.accent : C.muted,
        fontSize: 11, cursor: "pointer", fontFamily: "inherit", transition: "all 0.2s" }}>
      {copied ? "✓ Copied" : "Copy"}
    </button>
  );
};

const ColorSeq = ({ seq, hlStart, hlEnd }) => (
  <span>{(seq || "").split("").map((b, i) => (
    <span key={i} style={{
      color: BASE_COL[b] || C.text,
      fontWeight: hlStart != null && i >= hlStart && i < hlEnd ? 800 : 400,
      background: hlStart != null && i >= hlStart && i < hlEnd ? `${C.warn}25` : "transparent",
      borderRadius: 2,
    }}>{b}</span>
  ))}</span>
);

const Metric = ({ label, value, unit, good }) => (
  <div style={{ textAlign: "center", padding: "8px 12px" }}>
    <div style={{ fontSize: 10, color: C.muted, textTransform: "uppercase", letterSpacing: "0.08em" }}>{label}</div>
    <div style={{ fontSize: 18, fontWeight: 800, color: good ? C.accent : C.text, marginTop: 2 }}>
      {value}<span style={{ fontSize: 11, fontWeight: 400, color: C.muted }}> {unit}</span>
    </div>
  </div>
);

// ═════════════════════════════════════════════════════════════════════════
// Main App
// ═════════════════════════════════════════════════════════════════════════
export default function App() {
  const [inputType, setInputType] = useState("gene_name");
  const [identifier, setIdentifier] = useState("");
  const [organism, setOrganism] = useState("");
  const [fastaSeq, setFastaSeq] = useState("");
  const [jobId, setJobId] = useState(null);
  const [status, setStatus] = useState(null);
  const [results, setResults] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [health, setHealth] = useState(null);
  const pollRef = useRef(null);

  useEffect(() => { fetch(`${API}/api/health`).then(r => r.json()).then(setHealth).catch(() => {}); }, []);

  const poll = useCallback(async (id) => {
    try {
      const r = await fetch(`${API}/api/status/${id}`);
      const d = await r.json();
      setStatus(d);
      if (d.status === "complete") {
        clearInterval(pollRef.current);
        const rr = await fetch(`${API}/api/results/${id}`);
        setResults(await rr.json());
      } else if (d.status === "error") {
        clearInterval(pollRef.current);
        setError(d.error);
      }
    } catch (e) { setError(e.message); clearInterval(pollRef.current); }
  }, []);

  useEffect(() => {
    if (!jobId) return;
    pollRef.current = setInterval(() => poll(jobId), 1500);
    poll(jobId);
    return () => clearInterval(pollRef.current);
  }, [jobId, poll]);

  const submit = async () => {
    setError(null); setResults(null); setStatus(null); setSubmitting(true);
    const payload = { input_type: inputType, organism, srna_length: 24, intarna_mode: "H" };
    if (inputType === "fasta") payload.sequence = fastaSeq;
    else payload.identifier = identifier;
    try {
      const r = await fetch(`${API}/api/submit`, { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      const d = await r.json();
      if (d.error) throw new Error(d.error);
      setJobId(d.job_id);
    } catch (e) { setError(e.message); }
    setSubmitting(false);
  };

  const reset = () => { clearInterval(pollRef.current); setJobId(null); setStatus(null); setResults(null); setError(null); };
  const canSubmit = !submitting && (inputType === "fasta" ? fastaSeq.trim().length > 10 : identifier.trim().length > 0);

  // Styles
  const sCard = { background: C.s1, border: `1px solid ${C.border}`, borderRadius: 12, padding: 24, marginBottom: 20 };
  const sInput = { width: "100%", padding: "10px 14px", background: C.s2, border: `1px solid ${C.border}`,
    borderRadius: 8, color: C.text, fontSize: 14, fontFamily: "inherit", outline: "none", boxSizing: "border-box" };
  const sTextarea = { ...sInput, resize: "vertical", minHeight: 90, fontSize: 13 };
  const sLabel = { display: "block", fontSize: 10, fontWeight: 700, textTransform: "uppercase",
    letterSpacing: "0.1em", color: C.muted, marginBottom: 5 };
  const sBtn = { padding: "12px 28px", background: `linear-gradient(135deg, ${C.accent}, ${C.a2})`,
    color: C.bg, border: "none", borderRadius: 8, fontSize: 14, fontWeight: 700,
    fontFamily: "inherit", cursor: "pointer" };
  const sSeq = { fontFamily: "'JetBrains Mono', 'Fira Code', monospace", fontSize: 13,
    lineHeight: 2, letterSpacing: "0.06em", background: C.s2, padding: 14, borderRadius: 8,
    overflowX: "auto", wordBreak: "break-all", border: `1px solid ${C.border}` };

  // ── RENDER ──────────────────────────────────────────────────────────
  return (
    <div style={{ minHeight: "100vh", background: `linear-gradient(170deg, ${C.bg}, #0f1729, #0a1628)`,
      color: C.text, fontFamily: "'JetBrains Mono', 'Fira Code', monospace", fontSize: 14 }}>
      <div style={{ maxWidth: 900, margin: "0 auto", padding: "32px 20px" }}>

        {/* Header */}
        <div style={{ textAlign: "center", marginBottom: 40 }}>
          <div style={{ fontSize: 10, color: C.accent, letterSpacing: "0.25em", fontWeight: 700, marginBottom: 4 }}>
            PIPELINE v2.0
          </div>
          <h1 style={{ fontSize: 26, fontWeight: 700, background: `linear-gradient(135deg, ${C.accent}, ${C.a2})`,
            WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent", marginBottom: 4 }}>
            sRNA Designer
          </h1>
          <p style={{ color: C.muted, fontSize: 12 }}>
            Reporter 60-mer + antisense sRNA 24-mer → ready for Golden Gate assembly
          </p>
          {health && (
            <div style={{ marginTop: 8, fontSize: 11, display: "flex", gap: 14, justifyContent: "center" }}>
              <span style={{ color: health.intarna_installed ? C.ok : C.err }}>
                ● IntaRNA {health.intarna_installed ? "ready" : "missing"}
              </span>
              <span style={{ color: health.blast_installed ? C.ok : C.warn }}>
                ● BLAST+ {health.blast_installed ? "ready" : "missing"}
              </span>
            </div>
          )}
        </div>

        {/* ── INPUT FORM ──────────────────────────────────────────── */}
        {!results && (
          <div style={sCard}>
            <div style={{ display: "flex", gap: 0, marginBottom: 18, borderBottom: `1px solid ${C.border}` }}>
              {[["gene_name", "Gene Name"], ["accession", "Accession"], ["fasta", "FASTA"]].map(([k, l]) => (
                <button key={k} onClick={() => setInputType(k)}
                  style={{ padding: "10px 20px", fontSize: 12, fontWeight: inputType === k ? 700 : 500,
                    color: inputType === k ? C.accent : C.muted, background: "transparent", border: "none",
                    borderBottom: inputType === k ? `2px solid ${C.accent}` : "2px solid transparent",
                    cursor: "pointer", fontFamily: "inherit" }}>{l}</button>
              ))}
            </div>

            {inputType !== "fasta" ? (
              <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
                <div style={{ flex: 1, minWidth: 200 }}>
                  <label style={sLabel}>{inputType === "gene_name" ? "Gene name" : "Accession #"}</label>
                  <input style={sInput} value={identifier} onChange={e => setIdentifier(e.target.value)}
                    placeholder={inputType === "gene_name" ? "e.g. ompF, rpoS, lacZ" : "e.g. U00096, NM_001256799"} />
                </div>
                <div style={{ flex: 1, minWidth: 200 }}>
                  <label style={sLabel}>Organism</label>
                  <input style={sInput} value={organism} onChange={e => setOrganism(e.target.value)}
                    placeholder="e.g. Escherichia coli K-12" />
                </div>
              </div>
            ) : (
              <>
                <label style={sLabel}>Paste sequence (must include ≥30 bp upstream of start codon)</label>
                <textarea style={sTextarea} value={fastaSeq} onChange={e => setFastaSeq(e.target.value)}
                  placeholder={">my_gene\nATGCTAGCTAGC..."} rows={5} />
                <div style={{ marginTop: 10 }}>
                  <label style={sLabel}>Organism (for BLAST)</label>
                  <input style={sInput} value={organism} onChange={e => setOrganism(e.target.value)}
                    placeholder="e.g. Pseudomonas aeruginosa" />
                </div>
              </>
            )}

            <div style={{ marginTop: 20, display: "flex", alignItems: "center", gap: 16 }}>
              <button style={{ ...sBtn, ...(canSubmit ? {} : { opacity: 0.4, cursor: "not-allowed" }) }}
                onClick={submit} disabled={!canSubmit}>
                {submitting ? "Submitting …" : "Run Pipeline"}
              </button>
              {error && !status && <span style={{ color: C.err, fontSize: 12 }}>⚠ {error}</span>}
            </div>
          </div>
        )}

        {/* ── PROGRESS ────────────────────────────────────────────── */}
        {status && !results && (
          <div style={sCard}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div>
                {tag(status.status === "error" ? C.err : C.a2,
                  status.status.replace(/_/g, " ").toUpperCase())}
                <span style={{ color: C.muted, fontSize: 12, marginLeft: 8 }}>Job {status.id}</span>
              </div>
              <span style={{ fontSize: 22, fontWeight: 800, color: C.accent }}>{status.progress}%</span>
            </div>
            <div style={{ width: "100%", height: 5, background: C.s2, borderRadius: 3, marginTop: 12, overflow: "hidden" }}>
              <div style={{ width: `${status.progress}%`, height: "100%", borderRadius: 3, transition: "width 0.4s",
                background: `linear-gradient(90deg, ${C.accent}, ${C.a2})` }} />
            </div>
            {status.sd_sequence && (
              <div style={{ marginTop: 10, fontSize: 11, color: C.muted }}>
                SD: <span style={{ color: C.warn, fontWeight: 700 }}>{status.sd_sequence}</span>
                {" | "}{status.total_candidates} candidates
              </div>
            )}
            {status.status === "error" && (
              <div style={{ marginTop: 10, color: C.err, fontSize: 12 }}>{status.error || error}</div>
            )}
          </div>
        )}

        {/* ── RESULTS ─────────────────────────────────────────────── */}
        {results && (
          <div>
            {/* Reporter sequence */}
            <div style={{ ...sCard, borderTop: `3px solid ${C.a2}` }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 12 }}>
                <div>
                  <div style={{ fontSize: 10, color: C.muted, textTransform: "uppercase", letterSpacing: "0.1em" }}>
                    Reporter Insert — {results.reporter_60mer?.length || 60} bp
                  </div>
                  <div style={{ fontSize: 16, fontWeight: 700, marginTop: 2 }}>
                    {results.gene_name} <span style={{ color: C.muted, fontWeight: 400, fontSize: 12 }}>
                      {results.organism}
                    </span>
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8 }}>
                  {copyBtn(results.reporter_60mer || "")}
                  <button onClick={reset} style={{ background: C.s2, border: `1px solid ${C.border}`,
                    borderRadius: 6, padding: "4px 14px", color: C.muted, fontSize: 11,
                    cursor: "pointer", fontFamily: "inherit" }}>← New</button>
                </div>
              </div>

              <div style={{ marginTop: 14 }}>
                <label style={sLabel}>
                  Reporter 60-mer (30 upstream + {results.start_codon || "ATG"} + 27 downstream) — SD highlighted
                </label>
                <div style={sSeq}>
                  <ColorSeq seq={results.reporter_60mer}
                    hlStart={results.sd_pos_in_reporter}
                    hlEnd={results.sd_pos_in_reporter + (results.sd_sequence?.length || 0)} />
                </div>
                <div style={{ display: "flex", gap: 16, marginTop: 8, fontSize: 11, color: C.muted, flexWrap: "wrap" }}>
                  <span>SD: <b style={{ color: C.warn }}>{results.sd_sequence}</b> (pos {results.sd_pos_in_reporter})</span>
                  <span>{results.start_codon} at pos {results.atg_pos_in_reporter}</span>
                  <span>{results.total_tested} candidates tested</span>
                </div>
              </div>
            </div>

            {/* Top candidates */}
            <div style={{ marginBottom: 12, fontSize: 14, fontWeight: 700 }}>
              Top Candidates
              <span style={{ fontWeight: 400, fontSize: 11, color: C.muted, marginLeft: 8 }}>
                for GG assembly — sRNA 24-mer (rev comp, RNA shown as DNA for ordering)
              </span>
            </div>

            {(results.candidates || []).map((cand, i) => {
              const tier = TIERS[cand.tier] || TIERS.fail;
              const riskColor = RISK_COLORS[cand.off_target_risk] || C.dim;
              return (
                <div key={cand.id} style={{ ...sCard,
                  borderLeft: `3px solid ${tier.color}`,
                  ...(i === 0 ? { boxShadow: `0 0 20px ${tier.color}15` } : {}) }}>

                  {/* Header row */}
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      {tag(tier.color, `${tier.icon} ${tier.label}`)}
                      <span style={{ fontWeight: 700 }}>#{cand.rank}</span>
                      <span style={{ color: C.muted, fontSize: 11 }}>
                        pos {cand.window_start}–{cand.window_end} in reporter
                        {" | "}SD overlap: {cand.sd_overlap_bp} bp
                      </span>
                    </div>
                    {copyBtn(cand.srna_dna || cand.srna_rna?.replace(/U/g, "T") || "")}
                  </div>

                  {/* sRNA sequence */}
                  <div style={{ marginTop: 14 }}>
                    <label style={sLabel}>sRNA 24-mer — DNA (order this)</label>
                    <div style={sSeq}>
                      <ColorSeq seq={cand.srna_dna || cand.srna_rna?.replace(/U/g, "T")} />
                    </div>
                  </div>
                  <div style={{ marginTop: 8 }}>
                    <label style={sLabel}>sRNA as RNA (5'→3')</label>
                    <div style={{ ...sSeq, fontSize: 12, color: C.muted }}>
                      <ColorSeq seq={cand.srna_rna} />
                    </div>
                  </div>

                  {/* Metrics row */}
                  <div style={{ display: "flex", gap: 4, marginTop: 14, flexWrap: "wrap",
                    background: C.s2, borderRadius: 8, border: `1px solid ${C.border}` }}>
                    <Metric label="Binding E" value={cand.energy?.toFixed(1)} unit="kcal/mol"
                      good={cand.energy <= -35} />
                    <Metric label="Hybrid E" value={cand.E_hybrid?.toFixed(1)} unit="kcal/mol" />
                    <Metric label="ED₁ unfold" value={cand.ED1_sRNA_unfold?.toFixed(1)} unit="kcal/mol"
                      good={Math.abs(cand.ED1_sRNA_unfold || 0) < 3} />
                    <Metric label="ED₂ unfold" value={cand.ED2_target_unfold?.toFixed(1)} unit="kcal/mol"
                      good={Math.abs(cand.ED2_target_unfold || 0) < 3} />
                    <Metric label="ED total" value={cand.ed_total?.toFixed(1)} unit="kcal/mol"
                      good={cand.ed_total < 5} />
                    <div style={{ textAlign: "center", padding: "8px 12px" }}>
                      <div style={{ fontSize: 10, color: C.muted, textTransform: "uppercase", letterSpacing: "0.08em" }}>
                        Off-target
                      </div>
                      <div style={{ fontSize: 14, fontWeight: 700, color: riskColor, marginTop: 2 }}>
                        {cand.off_target_risk?.toUpperCase()}
                      </div>
                      <div style={{ fontSize: 10, color: C.dim }}>
                        {cand.blast_high_id_hits} high-ID hit{cand.blast_high_id_hits !== 1 ? "s" : ""}
                      </div>
                    </div>
                  </div>

                  {/* BLAST detail (collapsed) */}
                  {cand.blast_hits?.length > 0 && (
                    <details style={{ marginTop: 10 }}>
                      <summary style={{ color: C.muted, fontSize: 11, cursor: "pointer" }}>
                        BLAST hits ({cand.blast_hits.length})
                      </summary>
                      <div style={{ overflowX: "auto", marginTop: 6 }}>
                        <table style={{ width: "100%", fontSize: 11, borderCollapse: "collapse" }}>
                          <thead>
                            <tr style={{ color: C.dim, textAlign: "left", borderBottom: `1px solid ${C.border}` }}>
                              <th style={{ padding: 5 }}>Subject</th>
                              <th style={{ padding: 5 }}>Identity</th>
                              <th style={{ padding: 5 }}>E-value</th>
                              <th style={{ padding: 5 }}>Pos</th>
                            </tr>
                          </thead>
                          <tbody>
                            {cand.blast_hits.map((h, j) => (
                              <tr key={j} style={{ borderBottom: `1px solid ${C.border}10` }}>
                                <td style={{ padding: 5, maxWidth: 250, overflow: "hidden", textOverflow: "ellipsis" }}>
                                  {h.subject_id || h.title?.slice(0, 50)}
                                </td>
                                <td style={{ padding: 5 }}>{h.identity_pct || "–"}%</td>
                                <td style={{ padding: 5 }}>{h.evalue ?? "–"}</td>
                                <td style={{ padding: 5 }}>{h.start}–{h.end}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </details>
                  )}

                  {/* KLD Cloning Primers (SapI → storage vector → reporter) */}
                  {cand.kld_primers && (
                    <details style={{ marginTop: 10 }}>
                      <summary style={{ color: C.a3, fontSize: 11, cursor: "pointer", fontWeight: 600 }}>
                        ▸ KLD cloning primers (inverse PCR + SapI → GG)
                      </summary>
                      <div style={{ marginTop: 10, background: C.s2, borderRadius: 8, padding: 14,
                        border: `1px solid ${C.border}` }}>
                        {/* Forward primer */}
                        <div style={{ marginBottom: 12 }}>
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                            <label style={sLabel}>
                              Forward primer ({cand.kld_primers.fwd_length} nt)
                            </label>
                            {copyBtn(cand.kld_primers.fwd_primer || "")}
                          </div>
                          <div style={{ ...sSeq, fontSize: 12, marginTop: 4 }}>
                            <span style={{ color: C.accent, fontWeight: 700 }}>
                              {cand.kld_primers.fwd_srna_portion}
                            </span>
                            <span style={{ color: C.a3 }}>
                              {cand.kld_primers.fwd_tail}
                            </span>
                          </div>
                          <div style={{ fontSize: 10, color: C.dim, marginTop: 4 }}>
                            <span style={{ color: C.accent }}>■</span> sRNA 24-mer
                            {" "}<span style={{ color: C.a3 }}>■</span> SapI tail + vector overlap
                          </div>
                        </div>
                        {/* Reverse primer */}
                        <div>
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                            <label style={sLabel}>
                              Reverse primer ({cand.kld_primers.rev_length} nt) — fixed
                            </label>
                            {copyBtn(cand.kld_primers.rev_primer || "")}
                          </div>
                          <div style={{ ...sSeq, fontSize: 12, marginTop: 4, color: C.a3 }}>
                            {cand.kld_primers.rev_primer}
                          </div>
                        </div>
                        {/* SapI overhangs */}
                        <div style={{ marginTop: 10, fontSize: 10, color: C.muted,
                          padding: "8px 10px", background: `${C.bg}80`, borderRadius: 6 }}>
                          SapI overhangs after digestion:
                          <b style={{ color: C.warn }}> {cand.kld_primers.sapI_overhang_fwd}</b> /
                          <b style={{ color: C.warn }}> {cand.kld_primers.sapI_overhang_rev}</b>
                          <span style={{ color: C.dim }}> — lowercase bases mark cut boundary</span>
                        </div>
                      </div>
                    </details>
                  )}
                </div>
              );
            })}

            {/* CSV download */}
            <div style={{ display: "flex", gap: 12, marginTop: 8, flexWrap: "wrap" }}>
              <a href={`${API}/api/csv/${jobId}`} download style={{ ...sBtn, textDecoration: "none",
                fontSize: 12, padding: "10px 20px", background: C.s2, color: C.text,
                border: `1px solid ${C.border}` }}>
                ↓ Download full CSV
              </a>
            </div>

            {/* All results table */}
            {results.total_tested > 3 && (
              <details style={{ marginTop: 16 }}>
                <summary style={{ color: C.muted, fontSize: 12, cursor: "pointer", padding: "8px 0" }}>
                  All {results.total_tested} candidates
                </summary>
                <div style={{ ...sCard, maxHeight: 350, overflowY: "auto", padding: 10, marginTop: 8 }}>
                  <table style={{ width: "100%", fontSize: 11, borderCollapse: "collapse" }}>
                    <thead>
                      <tr style={{ color: C.dim, textAlign: "left", borderBottom: `1px solid ${C.border}` }}>
                        {["#", "Pos", "SD bp", "Energy", "ED tot", "Tier", "sRNA DNA"].map(h => (
                          <th key={h} style={{ padding: 5 }}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {(results.candidates_all || results.candidates || []).map((r, i) => {
                        const t = TIERS[r.tier] || TIERS.fail;
                        return (
                          <tr key={i} style={{ borderBottom: `1px solid ${C.border}10` }}>
                            <td style={{ padding: 5, color: C.dim }}>{r.rank}</td>
                            <td style={{ padding: 5 }}>{r.window_start}–{r.window_end}</td>
                            <td style={{ padding: 5 }}>{r.sd_overlap_bp}</td>
                            <td style={{ padding: 5, fontWeight: 700, color: i < 3 ? C.accent : C.text }}>
                              {r.energy?.toFixed(1)}</td>
                            <td style={{ padding: 5 }}>{r.ed_total?.toFixed(1)}</td>
                            <td style={{ padding: 5 }}>{tag(t.color, t.label)}</td>
                            <td style={{ padding: 5, fontFamily: "monospace", fontSize: 10, color: C.muted }}>
                              {(r.srna_dna || "").slice(0, 28)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
          </div>
        )}

        {/* Pipeline diagram */}
        {!status && !results && (
          <div style={{ ...sCard, background: `${C.s1}90`, marginTop: 28, textAlign: "center" }}>
            <div style={{ fontSize: 10, color: C.muted, letterSpacing: "0.15em", marginBottom: 10 }}>WHAT IT DOES</div>
            <div style={{ display: "flex", justifyContent: "center", alignItems: "center", flexWrap: "wrap", gap: 0 }}>
              {[
                ["Fetch gene", C.a2], ["→", C.dim],
                ["60bp reporter", C.accent], ["→", C.dim],
                ["Find SD", C.warn], ["→", C.dim],
                ["24-mer sRNAs", C.a3], ["→", C.dim],
                ["IntaRNA score", C.accent], ["→", C.dim],
                ["BLAST check", C.warn], ["→", C.dim],
                ["KLD primers", C.a3],
              ].map(([t, c], i) => (
                <span key={i} style={{ color: c, fontSize: 12, fontWeight: t === "→" ? 400 : 700,
                  padding: t === "→" ? "0 4px" : "4px 8px" }}>{t}</span>
              ))}
            </div>
            <div style={{ fontSize: 11, color: C.dim, marginTop: 12 }}>
              Outputs reporter 60-mer, sRNA 24-mer, and KLD primers with SapI overhangs for your GG vector
            </div>
          </div>
        )}

        <div style={{ textAlign: "center", marginTop: 40, fontSize: 10, color: C.dim }}>
          sRNA Designer · IntaRNA (Backofen Lab) · NCBI BLAST+ · sfGFP reporter
        </div>
      </div>
    </div>
  );
}
