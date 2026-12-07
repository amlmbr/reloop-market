"""Décision de la sous-requête d'authentification : extrait le jeton Bearer, le valide, mesure et journalise (sans jamais écrire le jeton)."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from ..core.metrics import DECISIONS, DURATION
from ..exceptions import AuthError, ValidatorUnavailable
from ..security import Principal, TokenValidator

log = logging.getLogger("reloop.gateway.auth")


@dataclass(frozen=True)
class Decision:
    outcome: str  # "accepted" | "rejected" | "unavailable"
    reason: str
    principal: Principal | None = None
    detail: str = ""


def bearer_token(authorization: str | None) -> str:
    """Retourne le jeton d'un en-tête `Authorization: Bearer <jeton>` (schéma insensible à la casse), sinon une chaîne vide."""
    if not authorization:
        return ""
    scheme, _, value = authorization.partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


class ValidationService:
    def __init__(self, validator: TokenValidator):
        self.validator = validator

    def decide(self, authorization: str | None, method: str, path: str, correlation_id: str) -> Decision:
        started = time.perf_counter()
        try:
            principal = self.validator.validate(bearer_token(authorization))
            decision = Decision("accepted", "ok", principal)
        except AuthError as e:
            decision = Decision("rejected", e.reason, detail=e.detail)
        except ValidatorUnavailable as e:
            decision = Decision("unavailable", "jwks_unavailable", detail=str(e))
        elapsed = time.perf_counter() - started
        DECISIONS.labels(decision.outcome, decision.reason).inc()
        DURATION.observe(elapsed)
        if decision.outcome != "accepted":  # les refus sont des événements de sécurité ; les acceptations sont tracées par le journal d'accès de la gateway
            log.warning("authentification refusée", extra={"event": f"auth.{decision.outcome}", "reason": decision.reason, "method": method,
                                                          "path": path, "correlation_id": correlation_id, "duration_ms": round(elapsed * 1000, 2)})
        return decision
