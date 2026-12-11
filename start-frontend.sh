#!/usr/bin/env bash
# ReLoop Market : lance seulement le FRONTEND (boutique client 8081 et back-office 8082).   ./start-frontend.sh
# Prerequis : le backend tourne deja (./start-backend.sh) ; Node 22 ou plus.   Arreter : ./stop-all.sh
set -euo pipefail
cd "$(dirname "$0")"
python scripts/up.py --frontend "$@"
