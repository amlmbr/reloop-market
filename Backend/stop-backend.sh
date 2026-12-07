#!/usr/bin/env bash
set -euo pipefail
# Arrête les conteneurs du Backend (données conservées).
cd "$(dirname "$0")/.."
docker compose --profile core --profile data --profile observability --profile batch down
