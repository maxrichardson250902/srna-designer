# =============================================================================
# sRNA Designer Pipeline – Docker Image
# =============================================================================
# Includes: Python 3.12, IntaRNA (via conda), BLAST+, Flask backend
# =============================================================================
FROM continuumio/miniconda3:latest

LABEL maintainer="sRNA Pipeline"
LABEL description="Automated sRNA design pipeline with IntaRNA and BLAST+"

# System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    git \
    wget \
    && rm -rf /var/lib/apt/lists/*

# Install IntaRNA + BLAST via conda (bioconda channel)
RUN conda config --add channels defaults && \
    conda config --add channels bioconda && \
    conda config --add channels conda-forge && \
    conda install -y \
        intarna>=3.3 \
        blast>=2.14 \
        python=3.12 \
    && conda clean -afy

# Python dependencies
WORKDIR /app
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# Copy application code
COPY backend/ /app/backend/
COPY frontend/ /app/frontend/

# Create results directory
RUN mkdir -p /data/results /data/blast_db

# Environment
ENV ENTREZ_EMAIL="your-email@example.com"
ENV RESULTS_DIR="/data/results"
ENV BLAST_DB=""
ENV PORT=5000
ENV WORKERS=2

# IntaRNA thread count — keep low on laptops, raise on beefy machines
ENV INTARNA_THREADS=2

EXPOSE 5000

WORKDIR /app/backend
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--timeout", "3600", "app:app"]
