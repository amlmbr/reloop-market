"""Test de fumée Azure / Microsoft Foundry : UN appel réel minimal (réponse + appel d'outil) sur le déploiement configuré. À lancer par un humain, une fois la configuration fournie.

Ce script ne crée AUCUNE ressource Azure et ne déploie rien : il appelle un déploiement de modèle EXISTANT. Il peut engendrer un coût minime (quelques centaines de jetons) : il n'est jamais
lancé automatiquement par les tests ni par `scripts/up.py`.

Variables lues dans l'environnement (ou `.env`, jamais affichées) : FOUNDRY_ENDPOINT, FOUNDRY_DEPLOYMENT, FOUNDRY_API_VERSION, FOUNDRY_AUTH (entra | api_key), FOUNDRY_API_KEY (api_key seulement).
Codes de sortie : 0 = appel réussi (le fournisseur peut alors être déclaré « prêt »), 2 = NOT_CONFIGURED (rien n'a été appelé), 3 = configuré mais appel en échec (cause affichée sans secret).

    python scripts/foundry_smoke.py
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Backend" / "innovations" / "assistant-service"))

from app.clients.providers.base import ProviderNotConfigured, ProviderRefused, ProviderUnavailable  # noqa: E402
from app.clients.providers.foundry import FoundryProvider  # noqa: E402


def load_env() -> None:
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.startswith("FOUNDRY_") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip().strip('"'))


async def main() -> int:
    load_env()
    p = FoundryProvider(os.environ.get("FOUNDRY_ENDPOINT", ""), os.environ.get("FOUNDRY_DEPLOYMENT", ""), os.environ.get("FOUNDRY_API_VERSION", ""),
                        os.environ.get("FOUNDRY_AUTH", "entra"), os.environ.get("FOUNDRY_API_KEY", ""))
    problem = p.config_problem()
    if problem:
        print(f"NOT_CONFIGURED — {problem}. Aucun appel n'a été fait.")
        return 2
    tool = {"type": "function", "function": {"name": "get_time", "description": "Donne l'heure d'un fuseau",
                                             "parameters": {"type": "object", "properties": {"zone": {"type": "string", "enum": ["Europe/Paris"]}}, "required": ["zone"]}}}
    try:
        r1 = await p.chat([{"role": "user", "content": "Réponds uniquement : bonjour"}], [])
        r2 = await p.chat([{"role": "user", "content": "Quelle heure est-il à Paris ? Utilise l'outil."}], [tool])
    except ProviderNotConfigured as e:
        print(f"NOT_CONFIGURED — {e}")
        return 2
    except ProviderRefused as e:
        print(f"REFUSÉ ({e.kind}) — vérifier l'identité et les rôles du service sur la ressource. Aucun contournement n'est tenté.")
        return 3
    except ProviderUnavailable as e:
        print(f"INDISPONIBLE ({e.kind}) — {e.detail}")
        return 3
    print(f"OK — réponse reçue ({len(r1.text)} car.), appel d'outil {'obtenu' if any(c.name == 'get_time' for c in r2.tool_calls) else 'NON obtenu'} ; modèle/déploiement : {r1.model}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
