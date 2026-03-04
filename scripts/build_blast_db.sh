#!/usr/bin/env bash
# =============================================================================
# Download a bacterial genome from NCBI and build a local BLAST database
# =============================================================================
# Usage:
#   ./build_blast_db.sh <accession> [output_dir]
#
# Example:
#   ./build_blast_db.sh GCF_000005845.2 ./blast_db    # E. coli K-12 MG1655
#   ./build_blast_db.sh GCF_000009045.1 ./blast_db    # Bacillus subtilis 168
# =============================================================================
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <RefSeq_assembly_accession> [output_dir]"
    echo ""
    echo "Common bacterial genomes:"
    echo "  GCF_000005845.2  – E. coli K-12 MG1655"
    echo "  GCF_000009045.1  – Bacillus subtilis 168"
    echo "  GCF_000006765.1  – Pseudomonas aeruginosa PAO1"
    echo "  GCF_000196035.1  – Staphylococcus aureus NCTC 8325"
    echo "  GCF_000006925.2  – Salmonella enterica LT2"
    exit 1
fi

ACCESSION="$1"
OUT_DIR="${2:-./blast_db}"
mkdir -p "$OUT_DIR"

echo "╔══════════════════════════════════════════════════════╗"
echo "║       BLAST Database Builder                        ║"
echo "╚══════════════════════════════════════════════════════╝"
echo ""
echo "Accession:  $ACCESSION"
echo "Output dir: $OUT_DIR"
echo ""

# Download genome FASTA from NCBI datasets
GENOME_FILE="$OUT_DIR/${ACCESSION}.fna"

if [ -f "$GENOME_FILE" ]; then
    echo "[OK] Genome file already exists: $GENOME_FILE"
else
    echo "[INFO] Downloading genome from NCBI …"

    # Try datasets CLI first
    if command -v datasets &>/dev/null; then
        datasets download genome accession "$ACCESSION" --include genome --filename "$OUT_DIR/genome.zip"
        unzip -o "$OUT_DIR/genome.zip" -d "$OUT_DIR/tmp_genome"
        find "$OUT_DIR/tmp_genome" -name "*.fna" -exec cp {} "$GENOME_FILE" \;
        rm -rf "$OUT_DIR/genome.zip" "$OUT_DIR/tmp_genome"
    else
        # Fallback: direct FTP download
        # Convert accession to FTP path
        ACC_NUM=$(echo "$ACCESSION" | sed 's/GCF_//' | sed 's/\..*//')
        P1="${ACC_NUM:0:3}"
        P2="${ACC_NUM:3:3}"
        P3="${ACC_NUM:6:3}"

        FTP_BASE="https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/${P1}/${P2}/${P3}"

        # Find the actual directory name
        echo "[INFO] Resolving FTP path for $ACCESSION …"
        DIR_NAME=$(curl -sL "$FTP_BASE/" | grep -oP 'href="'"$ACCESSION"'[^"]*"' | head -1 | tr -d '"' | sed 's/href=//')

        if [ -z "$DIR_NAME" ]; then
            echo "[FAIL] Could not resolve FTP path. Try installing NCBI datasets:"
            echo "       conda install -c conda-forge ncbi-datasets-cli"
            exit 1
        fi

        FASTA_URL="${FTP_BASE}/${DIR_NAME}/${DIR_NAME}_genomic.fna.gz"
        echo "[INFO] Downloading: $FASTA_URL"
        curl -sL "$FASTA_URL" | gunzip > "$GENOME_FILE"
    fi

    echo "[OK] Downloaded genome: $GENOME_FILE ($(wc -c < "$GENOME_FILE") bytes)"
fi

# Build BLAST database
DB_NAME="$OUT_DIR/${ACCESSION}"
echo ""
echo "[INFO] Building BLAST database …"
makeblastdb \
    -in "$GENOME_FILE" \
    -dbtype nucl \
    -out "$DB_NAME" \
    -parse_seqids \
    -title "$ACCESSION"

echo ""
echo "[OK] BLAST database built: $DB_NAME"
echo ""
echo "Add this to your .env file:"
echo "  BLAST_DB=$DB_NAME"
echo ""
