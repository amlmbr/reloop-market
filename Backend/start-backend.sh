#!/usr/bin/env bash
set -euo pipefail
# Lance TOUT le Backend (sans les applications web).   ./Backend/start-backend.sh
cd "$(dirname "$0")/.."
python scripts/up.py --backend
