"""Démonstration « Azure indisponible » sur la pile réelle : à lancer APRÈS avoir redémarré assistant-service avec un point d'accès Foundry volontairement injoignable
(un port fermé de l'hôte). Aucun appel Azure n'est fait : on prouve la BASCULE vers Llama local, pas le fonctionnement d'Azure.

    # 1) redémarrer le service avec un faux point d'accès fermé (clé factice, non secrète)
    FOUNDRY_ENDPOINT=http://host.docker.internal:9 FOUNDRY_DEPLOYMENT=simulated-down FOUNDRY_API_VERSION=2024-10-21 FOUNDRY_AUTH=api_key FOUNDRY_API_KEY=not-a-real-key \
        docker compose --profile core up -d --build assistant-service
    # 2) lancer cette démonstration
    python scripts/demo_azure_indisponible.py
    # 3) rétablir la configuration normale
    docker compose --profile core up -d --build assistant-service
"""
from __future__ import annotations

import importlib.util
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402

_spec = importlib.util.spec_from_file_location("assistant_conftest", ROOT / "tests" / "integration" / "assistant" / "assistant_support.py")
C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(C)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    tok = kc.login("reloop-admin-web", "admin.demo", kc.seed_password()).access_token
    st = httpx.get(f"{C.ASSISTANT}/v1/assistant/status", headers=C.H(tok), timeout=30).json()
    print(f"Avant : état={st['state']} · azure={st['azure']['state']} · local={st['local']['state']}")
    if not st["azure"]["configured"]:
        print("Azure n'est pas configuré : suivre l'en-tête de ce script pour simuler un point d'accès injoignable.")
        return 2
    for i, q in enumerate(["Affiche les commandes en échec aujourd'hui", "Que faire après un contrôle non conforme ?"], 1):
        t0 = time.time()
        t = C.ask(tok, q, base=C.GATEWAY)
        r = t["result"]
        print(f"\n[{i}] « {q} » → {t['state']} en {time.time() - t0:.1f} s · fournisseur={r['provider']} · mode={r['mode']}")
        print("    limites :", r["limits"])
        print("    étapes  :", [s["label"] for s in t["steps"]])
        print("    actions enregistrées :", len(r["actions"]))
    st = httpx.get(f"{C.ASSISTANT}/v1/assistant/status", headers=C.H(tok), timeout=30).json()
    print(f"\nAprès : état={st['state']} · échecs consécutifs={st['consecutive_failures']} · disjoncteur ouvert={st['breaker_open']} · dernière cause={st['last_failover_cause']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
