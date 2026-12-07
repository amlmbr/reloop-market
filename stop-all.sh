#!/usr/bin/env bash
set -euo pipefail
# Arrête TOUT (les données sont conservées).   ./stop-all.sh
cd "$(dirname "$0")"
python scripts/up.py --down
