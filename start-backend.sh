#!/usr/bin/env bash
# ReLoop Market : lance tout le BACKEND (sans les applications web).   ./start-backend.sh
# Bases, Keycloak, services metier, passerelle, Kafka, Spark, MinIO, Airflow, Flink (apres publication de l'instantane batch), Mailpit,
# Prometheus, Grafana + donnees de demonstration. Premiere fois : 25 a 40 minutes ; ensuite 3 a 5 minutes ; environ 10 Go de memoire pour Docker.
# Options transmises a scripts/up.py : --no-seed, --no-build, --rebuild.   Arreter : ./stop-all.sh (donnees conservees)
set -euo pipefail
cd "$(dirname "$0")"
python scripts/up.py --backend "$@"
