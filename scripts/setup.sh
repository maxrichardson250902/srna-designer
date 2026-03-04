#!/usr/bin/env bash
# =============================================================================
# sRNA Designer Pipeline – Setup Script
# =============================================================================
# Installs all dependencies on a bare Ubuntu/Debian server.
# For Docker deployment, just use: docker compose up --build
# =============================================================================
set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

info()  { echo -e "${CYAN}[INFO]${NC}  $*"; }
ok()    { echo -e "${GREEN}[OK]${NC}    $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
fail()  { echo -e "${RED}[FAIL]${NC}  $*"; exit 1; }

echo ""
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║           sRNA Designer Pipeline – Installer                ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""

# ── 1. System dependencies ─────────────────────────────────────────────────
info "Installing system packages …"
sudo apt-get update -qq
sudo apt-get install -y -qq \
    build-essential curl git wget python3 python3-pip python3-venv \
    ncbi-blast+ \
    2>/dev/null
ok "System packages installed"

# ── 2. Conda / Mamba (for IntaRNA) ──────────────────────────────────────────
if ! command -v conda &>/dev/null; then
    info "Conda not found – installing Miniforge …"
    wget -q "https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-$(uname)-$(uname -m).sh" -O /tmp/miniforge.sh
    bash /tmp/miniforge.sh -b -p "$HOME/miniforge3"
    export PATH="$HOME/miniforge3/bin:$PATH"
    conda init bash
    ok "Miniforge installed"
else
    ok "Conda already available"
fi

# ── 3. IntaRNA via conda ───────────────────────────────────────────────────
info "Installing IntaRNA via bioconda …"
conda config --add channels defaults 2>/dev/null || true
conda config --add channels bioconda 2>/dev/null || true
conda config --add channels conda-forge 2>/dev/null || true

if ! command -v IntaRNA &>/dev/null; then
    conda install -y intarna
    ok "IntaRNA installed"
else
    ok "IntaRNA already installed: $(IntaRNA --version 2>&1 | head -1)"
fi

# ── 4. Python virtual environment ──────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$PROJECT_DIR/.venv"

info "Creating Python virtual environment at $VENV_DIR …"
python3 -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"

pip install --upgrade pip -q
pip install -r "$PROJECT_DIR/backend/requirements.txt" -q
ok "Python dependencies installed"

# ── 5. Configuration ───────────────────────────────────────────────────────
ENV_FILE="$PROJECT_DIR/.env"
if [ ! -f "$ENV_FILE" ]; then
    info "Creating .env file …"
    cat > "$ENV_FILE" <<'EOF'
# sRNA Pipeline Configuration
# ============================

# REQUIRED: Your email for NCBI Entrez API (they require this)
ENTREZ_EMAIL=your-email@example.com

# OPTIONAL: NCBI API key for higher rate limits (10 req/s instead of 3)
# Get one at: https://www.ncbi.nlm.nih.gov/account/settings/
ENTREZ_API_KEY=

# OPTIONAL: Path to a local BLAST database for faster off-target searches
# Build with: makeblastdb -in genome.fasta -dbtype nucl -out /data/blast_db/mydb
BLAST_DB=

# Server settings
PORT=5000
WORKERS=4
RESULTS_DIR=./results
EOF
    warn "Edit $ENV_FILE with your NCBI email before running!"
else
    ok ".env file already exists"
fi

mkdir -p "$PROJECT_DIR/results"

# ── 6. Verification ────────────────────────────────────────────────────────
echo ""
echo "──────────────────────────────────────────────────────"
info "Verifying installation …"

check_cmd() {
    if command -v "$1" &>/dev/null; then
        ok "$1 found"
    else
        warn "$1 NOT found – some features may not work"
    fi
}

check_cmd IntaRNA
check_cmd blastn
check_cmd python3

echo ""
echo "──────────────────────────────────────────────────────"
ok "Setup complete!"
echo ""
echo "  To start the server:"
echo ""
echo "    source $VENV_DIR/bin/activate"
echo "    cd $PROJECT_DIR/backend"
echo "    python app.py"
echo ""
echo "  Or with Docker:"
echo ""
echo "    cd $PROJECT_DIR"
echo "    docker compose up --build"
echo ""
echo "  Then open http://localhost:5000 in your browser."
echo ""
