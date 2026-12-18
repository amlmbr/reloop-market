#!/usr/bin/env python3
"""Vérifie que toute l'application est UP : interfaces web, API, connexion, outils et conteneurs. Lecture seule : aucune donnée n'est modifiée, aucun secret n'est affiché.

    python scripts/health_check.py            # tableau, code de sortie 1 si un élément obligatoire est arrêté
    python scripts/health_check.py --json     # même résultat en JSON

« obligatoire » = nécessaire à la boutique et au back-office ; « optionnel » = outil de supervision ou de démonstration (un profil Compose peut ne pas l'avoir lancé).
"""
from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# (nom, adresse, statuts acceptés, obligatoire)
HTTP = [
    ("Boutique client", "http://localhost:8081/", (200,), True),
    ("Back-office", "http://localhost:8082/", (200,), True),
    ("Passerelle API : santé", "http://localhost:18081/actuator/health/liveness", (200,), True),
    ("Catalogue public (sans connexion)", "http://localhost:18081/v1/catalog/public/referentials", (200,), True),
    ("Keycloak : realm reloop", "http://localhost:18080/realms/reloop/.well-known/openid-configuration", (200,), True),
    ("Keycloak : console d'administration", "http://localhost:18080/admin/master/console/", (200,), False),
    ("Mailpit (boîte de test des e-mails)", "http://127.0.0.1:18025/api/v1/info", (200,), False),
    ("Grafana", "http://localhost:13000/api/health", (200,), False),
    ("Prometheus", "http://localhost:19090/-/healthy", (200,), False),
    ("Airflow", "http://127.0.0.1:18085/health", (200,), False),
    ("Flink", "http://127.0.0.1:18082/overview", (200,), False),
    ("MinIO", "http://localhost:19000/minio/health/live", (200,), False),
    ("Assistant : modèle local (Ollama)", "http://127.0.0.1:11434/api/tags", (200,), False),
    ("insights-service", "http://localhost:8005/health/ready", (200,), False),
]


def probe(url: str) -> tuple[int | None, str]:
    try:
        with urllib.request.urlopen(url, timeout=6) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # noqa: BLE001 : injoignable
        return None, type(e).__name__


def containers() -> list[dict]:
    out = subprocess.run(["docker", "ps", "-a", "--filter", "name=reloop-market", "--format", "{{.Names}}|{{.State}}|{{.Status}}"], capture_output=True, text=True, encoding="utf-8")
    rows = []
    for line in out.stdout.splitlines():
        name, state, status = (line.split("|") + ["", ""])[:3]
        rows.append({"name": name.replace("reloop-market-", "").rsplit("-", 1)[0], "state": state, "status": status})
    return rows


def main() -> int:
    results = []
    for name, url, ok, required in HTTP:
        code, err = probe(url)
        results.append({"nom": name, "adresse": url, "code": code, "ok": code in ok, "obligatoire": required, "erreur": err})
    boxes = containers()
    # un conteneur d'initialisation sorti avec le code 0 est normal ; un service sorti ou « unhealthy » ne l'est pas
    down = [c for c in boxes if (c["state"] == "exited" and "(0)" not in c["status"] and not c["name"].endswith(("-init", "-grants", "-bootstrap", "-certs"))) or "unhealthy" in c["status"]]
    expected_down = {"stripe-stub"}                                  # faux Stripe : lancé seulement pour ses tests
    down = [c for c in down if c["name"] not in expected_down]
    if "--json" in sys.argv:
        print(json.dumps({"http": results, "conteneurs": boxes, "conteneurs_en_defaut": down}, ensure_ascii=False, indent=1))
    else:
        for r in results:
            mark = "OK " if r["ok"] else ("KO " if r["obligatoire"] else "-- ")
            print(f"{mark} {r['nom']:<42} {r['adresse']:<68} {r['code'] or r['erreur']}")
        running = sum(1 for c in boxes if c["state"] == "running")
        print(f"\nConteneurs : {running} en marche sur {len(boxes)} ; en défaut : {', '.join(c['name'] + ' (' + c['status'] + ')' for c in down) or 'aucun'}")
        print("Légende : OK = répond ; KO = obligatoire et muet ; -- = optionnel et muet (profil non lancé ?).")
    bad_required = [r for r in results if r["obligatoire"] and not r["ok"]]
    return 1 if bad_required or down else 0


if __name__ == "__main__":
    sys.exit(main())
