#!/usr/bin/env bash
# ReLoop Market : lance TOUTE l'application (backend complet + boutique client + back-office).   ./start-full.sh
# Equivaut a ./start-backend.sh puis ./start-frontend.sh. Boutique http://localhost:8081, back-office http://localhost:8082.
# Premiere fois : 25 a 40 minutes ; ensuite 3 a 5 minutes.   Arreter : ./stop-all.sh (donnees conservees)
set -euo pipefail
cd "$(dirname "$0")"
python scripts/up.py --all "$@"
