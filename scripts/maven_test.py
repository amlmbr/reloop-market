#!/usr/bin/env python3
"""Tests JUnit des modules Java (reloop-common, api-gateway, orders-service, stock-service, payment-service).

Le projet exige Java 21 et le JDK local est un 17 : la commande s'exécute donc dans l'image Maven/Temurin 21 (comme la construction des images).
Les dépendances sont mises en cache dans le volume Docker `reloop-m2` (premier passage : téléchargement).
Derrière un intermédiaire TLS (antivirus, proxy d'entreprise), déposer le PEM de l'autorité racine dans `Backend/services/corporate-ca.pem`
(jamais versionné) : il est ajouté au magasin de confiance du conteneur, comme dans le Dockerfile de chaque service Java.

    python scripts/maven_test.py                  # tous les modules
    python scripts/maven_test.py orders-service   # un module (et ceux dont il dépend)
    python scripts/maven_test.py flink-alerts     # le job Flink (module autonome, Java 17 cible)

Les modules Java qui utilisent JPA ont aussi des tests d'intégration sur un VRAI PostgreSQL : le conteneur Maven rejoint le réseau de la base JETABLE
de scripts/java_sandbox.py (créée au besoin ; jamais la pile Compose du projet). `--existing-db` les rejoue sur une COPIE de la base de la pile réelle (pg_dump en lecture seule) au lieu d'une base neuve ; `--no-sandbox` les ignore (ils sont alors « skipped », jamais verts à tort).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import java_sandbox  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SERVICES = ROOT / "Backend" / "services"
FLINK = ROOT / "Backend" / "data" / "flink-alerts"      # module autonome (hors Spring) : job Flink des alertes (ADR-034)
IMAGE = "maven:3.9-eclipse-temurin-21"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    args = [a for a in sys.argv[1:] if a not in ("--no-sandbox", "--existing-db")]
    existing = "--existing-db" in sys.argv[1:]
    sandbox = "--no-sandbox" not in sys.argv[1:]
    module = args[0] if args else None
    pem = SERVICES / "corporate-ca.pem"
    trust = ("keytool -importcert -noprompt -trustcacerts -cacerts -storepass changeit -alias corporate-ca -file /tmp/corporate-ca.pem >/dev/null; "
             if pem.exists() else "")
    standalone = module == "flink-alerts"
    sandbox = sandbox and not standalone
    scope = "" if standalone or not module else f"-pl {module} -am"
    cmd = ["docker", "run", "--rm", "-v", f"{FLINK if standalone else SERVICES}:/w", "-v", f"{ROOT / 'Backend' / 'contracts'}:/contracts:ro", "-v", "reloop-m2:/root/.m2", "-w", "/w"]
    if pem.exists():
        cmd += ["-v", f"{pem}:/tmp/corporate-ca.pem:ro"]
    if sandbox:
        if existing:
            java_sandbox.up_from_stack()   # base EXISTANTE : copie des schémas de la pile réelle (lecture seule côté pile)
        else:
            java_sandbox.down()   # base NEUVE à chaque passage : les migrations des services sont rejouées depuis zéro
            java_sandbox.up()
        cmd[2:2] = ["--network", java_sandbox.NETWORK, "-e", f"RELOOP_IT_DB_URL={java_sandbox.DB_URL}"]
    cmd += [IMAGE, "sh", "-c", f"{trust}mvn -B -ntp {scope} test"]
    print("[java] " + " ".join(cmd[:8]) + " … mvn test", flush=True)
    return subprocess.run(cmd, env={**os.environ, "MSYS_NO_PATHCONV": "1"}).returncode


if __name__ == "__main__":
    raise SystemExit(main())
