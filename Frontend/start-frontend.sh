#!/usr/bin/env bash
set -euo pipefail
# Lance SEULEMENT les applications web (le Backend doit déjà tourner).   ./Frontend/start-frontend.sh
cd "$(dirname "$0")/.."
python scripts/up.py --frontend
