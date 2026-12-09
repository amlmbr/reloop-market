"""Traduction des erreurs en réponses Problem (application/problem+json) avec identifiant de corrélation ; jamais de pile d'appel."""
from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .errors import Conflict, NotFound, Refused, Upstream

access_log = logging.getLogger("reloop.access")


def problem(request: Request, status: int, code: str, title: str, detail: str | None = None, headers: dict | None = None) -> JSONResponse:
    body = {"status": status, "code": code, "title": title, "correlation_id": getattr(request.state, "correlation_id", None)}
    if detail:
        body["detail"] = detail
    return JSONResponse(body, status_code=status, media_type="application/problem+json", headers=headers)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_exc(request: Request, exc: HTTPException):
        codes = {401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND", 422: "VALIDATION_ERROR"}
        return problem(request, exc.status_code, codes.get(exc.status_code, "ERROR"), str(exc.detail), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_exc(request: Request, exc: RequestValidationError):
        return problem(request, 422, "VALIDATION_ERROR", "requête invalide", detail="; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()))

    @app.exception_handler(NotFound)
    async def not_found(request: Request, exc: NotFound):
        return problem(request, 404, "NOT_FOUND", "demande introuvable")

    @app.exception_handler(Conflict)
    async def conflict(request: Request, exc: Conflict):
        return problem(request, 409, exc.code, "conflit", detail=exc.message)

    @app.exception_handler(PermissionError)
    async def forbidden(request: Request, exc: PermissionError):
        return problem(request, 403, "FORBIDDEN", "droits insuffisants pour cette action")

    @app.exception_handler(Upstream)
    async def upstream(request: Request, exc: Upstream):
        access_log.warning("service voisin indisponible", extra={"event": "upstream_unavailable", "reason": str(exc), "correlation_id": request.state.correlation_id})
        return problem(request, 503, "UPSTREAM_UNAVAILABLE", "service momentanément indisponible", detail="Un service voisin ne répond pas ; l'état n'a pas été modifié, réessayez.", headers={"Retry-After": "3"})

    @app.exception_handler(Refused)
    async def refused(request: Request, exc: Refused):
        return problem(request, exc.status if exc.status in (404, 409, 422) else 502, exc.code, "refusé par le service voisin", detail=exc.message)
