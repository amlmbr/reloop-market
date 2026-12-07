"""Cache des clés publiques Keycloak (JWKS) : durée de vie bornée, rechargement sur kid inconnu (rotation), anti-déni de service."""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

import httpx
import jwt

from ..core.metrics import JWKS_AGE, JWKS_REFRESH
from ..exceptions import AuthError, ValidatorUnavailable

Fetch = Callable[[], dict]


class JwksCache:
    """Clés lues sur `url`. Un `kid` inconnu déclenche UN rechargement, au plus un par `min_refresh` secondes : un attaquant qui
    présente des jetons à `kid` aléatoires ne transforme pas le validateur en générateur de requêtes vers Keycloak."""

    def __init__(self, url: str | None = None, ttl: float = 300, min_refresh: float = 10, timeout: float = 3.0,
                 fetch: Fetch | None = None, clock: Callable[[], float] = time.monotonic):
        if fetch is None and not url:
            raise ValueError("url ou fetch requis")
        self._fetch = fetch or (lambda: httpx.get(url, timeout=timeout).raise_for_status().json())
        self.ttl, self.min_refresh, self._clock = ttl, min_refresh, clock
        self._keys: dict[str, Any] = {}
        self._loaded_at: float | None = None
        self._last_attempt: float | None = None
        self._lock = threading.Lock()

    def age(self) -> float:
        return -1.0 if self._loaded_at is None else self._clock() - self._loaded_at

    def key_for(self, kid: str | None) -> Any:
        with self._lock:
            now = self._clock()
            fresh = self._loaded_at is not None and now - self._loaded_at < self.ttl
            if fresh and kid in self._keys:
                return self._keys[kid]
            # Rechargement : si le cache est vide ou périmé (on n'a plus de clé fiable), ou si l'intervalle minimal est écoulé.
            if not fresh or self._last_attempt is None or now - self._last_attempt >= self.min_refresh:
                self._refresh(now)
            if kid in self._keys:
                return self._keys[kid]
            raise AuthError("unknown_key", "clé de signature inconnue")

    def _refresh(self, now: float) -> None:
        self._last_attempt = now
        try:
            doc = self._fetch()
            keys = {}
            for jwk in doc.get("keys", []):
                if jwk.get("kty") == "RSA" and jwk.get("use", "sig") == "sig" and jwk.get("kid"):
                    keys[jwk["kid"]] = jwt.PyJWK(jwk).key
            if not keys:
                raise ValueError("JWKS sans clé de signature RSA")
        except Exception as e:
            JWKS_REFRESH.labels("error").inc()
            # Clés encore dans leur durée de vie : on continue de valider avec elles. Sinon, échec fermé.
            if self._loaded_at is None or now - self._loaded_at >= self.ttl:
                raise ValidatorUnavailable(f"JWKS indisponible ({type(e).__name__})") from e
            return
        self._keys, self._loaded_at = keys, now
        JWKS_REFRESH.labels("ok").inc()
        JWKS_AGE.set(0)
