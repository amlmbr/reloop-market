#!/usr/bin/env python3
"""UNE commande pour tout démarrer (exigence du sujet : « tout démarre avec une seule commande, expliquée dans le README »).

    python scripts/up.py                 # plateforme métier : bases, Keycloak, services, passerelle + données de démonstration
    python scripts/up.py --data          # + Kafka, MinIO, Spark, relais d'outbox, insights-service (temps réel, lac de données)
    python scripts/up.py --all           # + observabilité (Prometheus, Grafana, Tempo) et les deux applications web (8081 et 8082)
    python scripts/up.py --apps          # seulement + les applications web
    python scripts/up.py --backend       # TOUT le Backend (métier + temps réel + observabilité), sans les applications web
    python scripts/up.py --frontend      # SEULEMENT les deux applications web (export + service sur 8081 et 8082) : le Backend doit déjà tourner
    python scripts/up.py --down          # arrête tout (les volumes — donc les données — sont conservés) et les applications web

Étapes (chacune relançable sans risque) : vérif. de Docker -> .env avec secrets aléatoires (scripts/setup.py) -> environnement Python (.venv)
-> docker compose up --build --wait -> données de démonstration synthétiques (seed.py) -> [applications web exportées et servies] -> résumé des adresses.
Prérequis : Docker Desktop démarré, Python 3.12, Node 22+ (seulement avec --apps / --all). Aucun secret n'est affiché.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIN = os.name == "nt"
VENV_PY = ROOT / ".venv" / ("Scripts/python.exe" if WIN else "bin/python")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def say(msg: str) -> None:
    print(f"[up] {msg}", flush=True)


def run(cmd: list[str], **kw) -> None:
    r = subprocess.run(cmd, cwd=kw.pop("cwd", ROOT), **kw)
    if r.returncode != 0:
        raise SystemExit(f"[up] ÉCHEC ({r.returncode}) : {' '.join(cmd[:4])} …")


def compose(profiles: list[str], *args: str) -> list[str]:
    cmd = ["docker", "compose"]
    for p in profiles:
        cmd += ["--profile", p]
    return cmd + list(args)


def ensure_docker() -> None:
    if shutil.which("docker") is None:
        raise SystemExit("[up] Docker est introuvable : installez Docker Desktop.")
    if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        raise SystemExit("[up] Docker ne répond pas : démarrez Docker Desktop puis relancez (docs/runbooks/quickstart.md, section dépannage).")


def ensure_venv() -> None:
    if not VENV_PY.exists():
        say("création de l'environnement Python (.venv)")
        run([sys.executable, "-m", "venv", str(ROOT / ".venv")])
    probe = subprocess.run([str(VENV_PY), "-c", "import psycopg, pymongo"], capture_output=True)
    if probe.returncode != 0:
        say("installation des dépendances Python (Backend/data/database/requirements.txt)")
        cert = os.environ.get("PIP_CERT") or os.environ.get("REQUESTS_CA_BUNDLE")  # réseau d'entreprise à interception TLS : --cert, jamais --trusted-host
        run([str(VENV_PY), "-m", "pip", "install", "-q", "-r", "Backend/data/database/requirements.txt", *(["--cert", cert] if cert else [])])


def wait_http(url: str, what: str, seconds: int = 120) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status < 500:
                    return True
        except Exception:
            time.sleep(2)
    say(f"avertissement : {what} ne répond pas encore sur {url}")
    return False


def serve_apps() -> None:
    npm = (shutil.which("npm.cmd") if WIN else None) or shutil.which("npm") or shutil.which("npm.cmd")   # Windows : npm.cmd (le script « npm » sans extension n'est pas exécutable par CreateProcess)
    if not npm:
        raise SystemExit("[up] npm est introuvable : installez Node 22+ pour les applications web.")
    if not (ROOT / "node_modules").exists():
        say("installation des dépendances JavaScript (npm ci)")
        run([npm, "ci"])
    for app in ("customer", "admin"):
        say(f"export web de l'application {app}")
        run([npm, "run", "export:web", "-w", f"@reloop/{app}"])
    for app, port in (("customer", 8081), ("admin", 8082)):
        try:
            urllib.request.urlopen(f"http://localhost:{port}/", timeout=2)
            say(f"port {port} déjà servi : réutilisé")
            continue
        except Exception:
            pass
        npx = (shutil.which("npx.cmd") if WIN else None) or shutil.which("npx") or shutil.which("npx.cmd")
        flags = {"creationflags": 0x00000008 | 0x00000200} if WIN else {"start_new_session": True}  # détaché : survit à ce script
        subprocess.Popen([npx, "-y", "serve", "-s", str(ROOT / "Frontend" / "apps" / app / "dist"), "-l", str(port)], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        wait_http(f"http://localhost:{port}/", f"application {app}", 60)


def stop_apps() -> None:
    """Arrête les serveurs statiques des applications web (ports 8081 et 8082), au mieux : aucune erreur si rien ne tourne."""
    for port in (8081, 8082):
        if WIN:
            cmd = ["powershell", "-NoProfile", "-Command",
                   f"Get-NetTCPConnection -State Listen -LocalPort {port} -ErrorAction SilentlyContinue | ForEach-Object {{ Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }}"]
        else:
            cmd = ["sh", "-c", f"lsof -ti tcp:{port} -sTCP:LISTEN | xargs -r kill"]
        subprocess.run(cmd, capture_output=True)
    say("applications web arrêtées (ports 8081 et 8082 libérés)")


def ollama_hint() -> None:
    try:
        urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2)
    except Exception:
        say("note : Ollama ne répond pas sur localhost:11434 — l'assistant (A6) sera « indisponible » tant que `ollama serve` n'est pas lancé avec le modèle llama3.2")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", action="store_true", help="+ temps réel et lac de données (profil data)")
    ap.add_argument("--all", action="store_true", help="+ observabilité + applications web")
    ap.add_argument("--orchestration", action="store_true", help="+ Apache Airflow (profil orchestration, environ 1,4 Go de mémoire ; suppose --data)")
    ap.add_argument("--apps", action="store_true", help="+ applications web (export puis service sur 8081 / 8082)")
    ap.add_argument("--backend", action="store_true", help="tout le Backend (profils core + data + observability), sans les applications web")
    ap.add_argument("--frontend", action="store_true", help="seulement les applications web (le Backend doit déjà tourner)")
    ap.add_argument("--no-seed", action="store_true", help="ne recharge pas les données de démonstration")
    ap.add_argument("--rebuild", action="store_true", help="force la reconstruction de toutes les images (sinon seules les images absentes sont construites)")
    ap.add_argument("--down", action="store_true", help="arrête la plateforme (données conservées)")
    a = ap.parse_args()
    profiles = ["core"] + (["data", "observability"] if (a.all or a.backend) else ["data"] if a.data or a.orchestration else []) + (["orchestration"] if a.orchestration else [])

    if a.frontend:
        say("applications web seules (le Backend doit déjà tourner : python scripts/up.py --backend)")
        serve_apps()
        print("\n  Boutique (client)  http://localhost:8081\n  Back-office        http://localhost:8082\n  Arrêter : python scripts/up.py --down")
        return 0
    ensure_docker()
    if a.down:
        stop_apps()
        run(compose(["core", "data", "observability", "batch", "orchestration"], "down"))
        say("arrêté (volumes conservés ; `docker compose down -v` les supprimerait)")
        return 0

    say("1/5 secrets locaux (.env)")
    run([sys.executable, "scripts/setup.py"], stdout=subprocess.DEVNULL)
    say("2/5 environnement Python")
    ensure_venv()
    say(f"3/5 conteneurs ({', '.join(profiles)}) : les images absentes sont construites (plusieurs minutes la première fois)")
    run(compose(profiles, "up", "-d", *(["--build"] if a.rebuild else []), "--wait", "--wait-timeout", "900"))
    if not a.no_seed:
        say("4/5 données de démonstration (synthétiques, relançable)")
        run([str(VENV_PY), "Backend/data/database/seeds/seed.py"], stdout=subprocess.DEVNULL)
    else:
        say("4/5 données : ignorées (--no-seed)")
    if a.apps or a.all:
        say("5/5 applications web")
        serve_apps()
    else:
        say("5/5 applications web : non démarrées (--apps)")

    rows = [("Passerelle API", "http://localhost:18081"), ("Keycloak (connexion)", "http://localhost:18080"), ("PostgreSQL", "127.0.0.1:55432"), ("MongoDB", "127.0.0.1:57017")]
    if "data" in profiles:
        rows += [("MinIO (console)", "http://localhost:19001"), ("Spark (interface)", "http://localhost:14040"), ("insights-service", "http://localhost:8005/docs")]
    if "orchestration" in profiles:
        rows += [("Airflow (sans authentification, ce PC seulement)", "http://127.0.0.1:18085")]
    if "observability" in profiles:
        rows += [("Prometheus", "http://localhost:19090"), ("Grafana", "http://localhost:13000")]
    if a.apps or a.all:
        rows += [("Boutique (client)", "http://localhost:8081"), ("Back-office", "http://localhost:8082")]
    print("\n  Adresses :")
    for k, v in rows:
        print(f"    {k:<24} {v}")
    print("\n  Comptes de démonstration : customer.a, admin.demo, analyst.demo, logistics.demo… ; mot de passe = SEED_USER_PASSWORD dans .env (jamais affiché).")
    print("  Arrêter : python scripts/up.py --down")
    return 0


if __name__ == "__main__":
    sys.exit(main())
