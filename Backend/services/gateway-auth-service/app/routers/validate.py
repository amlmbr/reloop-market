"""GET /validate : point d'entrée INTERNE de la sous-requête `auth_request` de NGINX (jamais publié par la gateway).

Réponses : 204 = jeton accepté (identité vérifiée dans X-Auth-*) ; 401 = refus d'identité (+ WWW-Authenticate) ; 503 = validation impossible.
Le corps de la requête métier n'arrive pas ici (NGINX le supprime de la sous-requête)."""
from __future__ import annotations

from fastapi import APIRouter, Header, Request, Response

router = APIRouter()


def _www_authenticate(realm: str, reason: str) -> str:
    if reason == "missing":
        return f'Bearer realm="{realm}"'  # RFC 6750 §3.1 : aucune erreur n'est annoncée quand aucune identité n'a été présentée
    # Les valeurs d'en-tête HTTP sont en ASCII : le motif est un code court (expired, signature, audience...), pas une phrase accentuée.
    return f'Bearer realm="{realm}", error="invalid_token", error_description="{reason}"'


@router.get("/validate", include_in_schema=False)
def validate(request: Request, authorization: str | None = Header(default=None),
             x_original_method: str = Header(default="-"), x_original_uri: str = Header(default="-"),
             x_correlation_id: str = Header(default="-")) -> Response:
    path = x_original_uri.split("?", 1)[0][:200]  # jamais la chaîne de requête dans les journaux
    d = request.app.state.service.decide(authorization, x_original_method[:10], path, x_correlation_id[:64])
    if d.outcome == "accepted":
        return Response(status_code=204, headers={"X-Auth-Sub": d.principal.subject, "X-Auth-Roles": ",".join(sorted(d.principal.roles)),
                                                  "X-Auth-Client": d.principal.client_id or "-"})
    realm = request.app.state.settings.realm_label
    if d.outcome == "unavailable":
        return Response(status_code=503, headers={"X-Auth-Reason": d.reason, "Retry-After": "2"})
    return Response(status_code=401, headers={"WWW-Authenticate": _www_authenticate(realm, d.reason), "X-Auth-Reason": d.reason})
