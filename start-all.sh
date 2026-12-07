#!/usr/bin/env bash
set -euo pipefail
# ReLoop Market : lance TOUT en une commande (Backend dans Docker + applications web).   ./start-all.sh
cd "$(dirname "$0")"
python scripts/up.py --all
