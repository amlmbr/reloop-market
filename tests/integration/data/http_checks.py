"""Lecture d'une réponse JSON dans les tests : le statut est vérifié AVANT le corps, et un écart est journalisé sans jeton ni secret.

Aucun jeton n'est renouvelé ici : un 401 ou un 403 fait échouer le test avec de quoi en trouver la cause.
"""
import base64
import json
import re
import time
from datetime import datetime, timezone

import httpx

_JWT = re.compile(r"eyJ[\w\-.]+")
_SECRET = re.compile(r"(?i)(bearer\s+|(?:password|secret|token|api[_-]?key)[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+")


def redact(text: str) -> str:
    return _SECRET.sub(r"\1<masqué>", _JWT.sub("<jeton>", text))


def token_state(authorization: str) -> str:
    """Durée restante du jeton envoyé, lue dans sa date d'expiration ; le jeton lui-même n'est jamais écrit."""
    try:
        payload = authorization.split()[1].split(".")[1]
        left = int(json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["exp"] - time.time())
    except (IndexError, KeyError, ValueError):
        return "absent ou illisible"
    return f"expiré depuis {-left} s" if left < 0 else f"valable encore {left} s"


def read_json(response: httpx.Response, *expected: int):
    expected = expected or (200,)
    if response.status_code in expected:
        return response.json()
    request = response.request
    line = (f"[{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}] {request.method} {request.url.path} -> HTTP {response.status_code} "
            f"(attendu {' ou '.join(map(str, expected))}) ; jeton envoyé : {token_state(request.headers.get('authorization', ''))} "
            f"; www-authenticate : {redact(response.headers.get('www-authenticate', '-'))} ; corps : {redact(response.text)[:500]}")
    print(line)
    raise AssertionError(line)
