"""
sRNA Designer Pipeline – Flask Backend
=======================================
Serves the React frontend and exposes the API for job submission,
status polling, and results retrieval.
"""

import os
import json
import uuid
import logging
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from flask import Flask, request, jsonify, send_from_directory, Response
from flask_cors import CORS

from pipeline import (
    fetch_sequence_from_ncbi,
    parse_fasta_input,
    get_organism_from_accession,
    extract_reporter_and_find_sd,
    generate_candidate_srnas,
    run_intarna_batch,
    rank_and_filter,
    blast_candidates,
    format_output,
)

import subprocess

app = Flask(__name__, static_folder="../frontend/build", static_url_path="/")
CORS(app)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

JOBS: dict = {}
RESULTS_DIR = Path(os.environ.get("RESULTS_DIR", "/tmp/srna_results"))
RESULTS_DIR.mkdir(parents=True, exist_ok=True)
executor = ThreadPoolExecutor(max_workers=int(os.environ.get("WORKERS", 2)))


# ── Pipeline runner ───────────────────────────────────────────────────────

def _run_pipeline(job_id: str, params: dict):
    job = JOBS[job_id]
    try:
        # Step 1 – Fetch / parse sequence
        job["status"], job["progress"] = "fetching_sequence", 5
        input_type = params["input_type"]
        organism = params.get("organism", "")
        gene_name = params.get("identifier", "")

        if input_type == "fasta":
            header, sequence = parse_fasta_input(params["sequence"])
            if not organism:
                organism = header
            if not gene_name:
                gene_name = header.split()[0] if header else "custom"
        else:
            gene_name = params["identifier"]
            record = fetch_sequence_from_ncbi(gene_name, input_type, organism=organism)
            sequence = str(record.seq)
            if not organism:
                organism = get_organism_from_accession(record)

        job.update({"organism": organism, "gene_name": gene_name,
                     "sequence_length": len(sequence), "progress": 15})

        # Step 2 – Reporter 60-mer + SD detection
        job["status"], job["progress"] = "finding_sd", 20
        reporter_info = extract_reporter_and_find_sd(sequence)
        job["reporter_info"] = reporter_info
        job["progress"] = 30

        # Step 3 – Generate candidate sRNAs within reporter
        job["status"], job["progress"] = "generating_candidates", 35
        srna_len = int(params.get("srna_length", 24))
        candidates = generate_candidate_srnas(reporter_info, srna_length=srna_len)
        job["total_candidates"] = len(candidates)
        job["progress"] = 40

        # Step 4 – IntaRNA batch
        job["status"], job["progress"] = "running_intarna", 45
        intarna_results = run_intarna_batch(
            candidates, reporter_info["reporter_seq"],
            progress_cb=lambda pct: _upd(job, 45, 75, pct),
            mode=params.get("intarna_mode", "H"),
            threads=int(params.get("intarna_threads", 2)),
        )
        job["progress"] = 75

        # Step 5 – Rank + filter
        job["status"], job["progress"] = "ranking", 78
        ranked = rank_and_filter(intarna_results)
        top_n = int(params.get("top_n", 3))
        top = ranked[:top_n]
        job["progress"] = 82

        # Step 6 – BLAST top candidates
        job["status"], job["progress"] = "blasting", 85
        blast_data = blast_candidates(top, organism)
        job["progress"] = 95

        # Step 7 – Format output
        job["status"] = "formatting"
        output = format_output(reporter_info, ranked, blast_data,
                               gene_name=gene_name, organism=organism, top_n=top_n)
        job["results"] = output
        job["progress"] = 100
        job["status"] = "complete"
        job["completed_at"] = datetime.utcnow().isoformat()

        # Persist to disk
        (RESULTS_DIR / f"{job_id}.json").write_text(json.dumps(job, indent=2, default=str))
        logger.info(f"[{job_id}] Pipeline complete ✓")

    except Exception as exc:
        logger.exception(f"[{job_id}] Pipeline failed")
        job["status"] = "error"
        job["error"] = str(exc)


def _upd(job, lo, hi, pct):
    job["progress"] = int(lo + (hi - lo) * pct / 100)


# ── API routes ────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/submit", methods=["POST"])
def submit_job():
    data = request.json or {}
    input_type = data.get("input_type")
    if input_type not in ("gene_name", "accession", "fasta"):
        return jsonify({"error": "input_type must be gene_name | accession | fasta"}), 400
    if input_type == "fasta" and not data.get("sequence"):
        return jsonify({"error": "FASTA sequence is required"}), 400
    if input_type != "fasta" and not data.get("identifier"):
        return jsonify({"error": "Identifier is required"}), 400

    job_id = str(uuid.uuid4())[:8]
    JOBS[job_id] = {"id": job_id, "status": "queued", "progress": 0,
                     "created_at": datetime.utcnow().isoformat(), "params": data}
    executor.submit(_run_pipeline, job_id, data)
    return jsonify({"job_id": job_id}), 202


@app.route("/api/status/<job_id>")
def job_status(job_id):
    job = JOBS.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    ri = job.get("reporter_info", {})
    return jsonify({
        "id": job["id"], "status": job["status"],
        "progress": job.get("progress", 0), "organism": job.get("organism"),
        "gene_name": job.get("gene_name"),
        "sequence_length": job.get("sequence_length"),
        "reporter_length": ri.get("reporter_length"),
        "sd_sequence": ri.get("sd_sequence"),
        "sd_pos_in_reporter": ri.get("sd_pos_in_reporter"),
        "total_candidates": job.get("total_candidates"),
        "error": job.get("error"),
    })


@app.route("/api/results/<job_id>")
def job_results(job_id):
    job = JOBS.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    if job["status"] != "complete":
        return jsonify({"error": f"Job is {job['status']}"}), 400
    return jsonify(job["results"])


@app.route("/api/csv/<job_id>")
def job_csv(job_id):
    job = JOBS.get(job_id)
    if not job or job["status"] != "complete":
        return jsonify({"error": "Not ready"}), 404
    csv_text = job.get("results", {}).get("csv_text", "")
    return Response(csv_text, mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=srna_{job_id}.csv"})


@app.route("/api/health")
def health():
    intarna_ok, intarna_ver = False, None
    try:
        r = subprocess.run(["IntaRNA", "--version"], capture_output=True, text=True, timeout=5)
        intarna_ok = r.returncode == 0
        intarna_ver = (r.stdout or r.stderr).strip()
    except FileNotFoundError:
        pass

    blast_ok = False
    try:
        r = subprocess.run(["blastn", "-version"], capture_output=True, text=True, timeout=5)
        blast_ok = r.returncode == 0
    except FileNotFoundError:
        pass

    return jsonify({"status": "ok", "intarna_installed": intarna_ok,
                    "intarna_version": intarna_ver, "blast_installed": blast_ok})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
