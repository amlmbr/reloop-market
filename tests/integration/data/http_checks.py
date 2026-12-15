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
_SECRET = re.compile(r"(?i)((?:password|secret|token|api[_-]?key)[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+|(bearer\s+)[\w\-.~+/=]{20,}")


def redact(text: str) -> str:
    return _SECRET.sub(lambda m: (m.group(1) or m.group(2)) + "<masqué>", _JWT.sub("<jeton>", text))


def seconds_left(token: str) -> int | None:
    """Secondes avant l'expiration du jeton (négatif : déjà expiré), lues dans sa date `exp` ; None si le jeton est illisible."""
    try:
        payload = token.split(".")[1]
        return int(json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["exp"] - time.time())
    except (IndexError, KeyError, ValueError):
        return None


def token_state(authorization: str) -> str:
    """Durée restante du jeton envoyé ; le jeton lui-même n'est jamais écrit."""
    left = seconds_left(authorization.split()[-1]) if authorization else None
    if left is None:
        return "absent ou illisible"
    return f"expiré depuis {-left} s" if left < 0 else f"valable encore {left} s"


class TokenBook(dict):
    """Jetons de test par rôle. Un jeton dont la date d'expiration est PASSÉE (test long, veille du poste) est redemandé AVANT d'être lu : la décision ne vient que de la date `exp`
    du jeton, jamais d'une réponse du serveur. Un 401 ou un 403 reçu reste donc un échec du test (aucun renouvellement après un refus), et les durées de vie des jetons du produit
    ne sont pas touchées. Le renouvellement est signalé dans la sortie du test."""
    RENEW_BELOW = 10

    def __init__(self, makers: dict):
        super().__init__({role: make() for role, make in makers.items()})
        self._makers = dict(makers)

    def __getitem__(self, role):
        token = super().__getitem__(role)
        left = seconds_left(token)
        if left is not None and left < self.RENEW_BELOW:
            print(f"\njeton de test « {role} » redemandé avant usage : {'expiré depuis ' + str(-left) if left < 0 else 'expire dans ' + str(left)} s (test long ou veille du poste)")
            token = self._makers[role]()
            super().__setitem__(role, token)
        return token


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
