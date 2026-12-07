"""Traduction des erreurs en réponses Problem (application/problem+json) avec identifiant de corrélation ; jamais de pile d'appel."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .errors import Conflict, Forbidden, NotFound, ReceiptError


def problem(request: Request, status: int, code: str, title: str, detail: str | None = None, headers: dict | None = None) -> JSONResponse:
    body = {"status": status, "code": code, "title": title, "correlation_id": getattr(request.state, "correlation_id", None)}
    if detail:
        body["detail"] = detail
    return JSONResponse(body, status_code=status, media_type="application/problem+json", headers=headers)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_exc(request: Request, exc: HTTPException):
        codes = {401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
        return problem(request, exc.status_code, codes.get(exc.status_code, "ERROR"), str(exc.detail), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_exc(request: Request, exc: RequestValidationError):
        return problem(request, 422, "VALIDATION_ERROR", "requête invalide", "; ".join(f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in exc.errors())[:300])

    @app.exception_handler(NotFound)
    async def not_found(request: Request, exc: NotFound):
        return problem(request, 404, "NOT_FOUND", "introuvable")

    @app.exception_handler(Conflict)
    async def conflict(request: Request, exc: Conflict):
        return problem(request, 409, exc.code, "conflit d'état", exc.message)

    @app.exception_handler(Forbidden)
    async def forbidden(request: Request, exc: Forbidden):
        return problem(request, 403, "FORBIDDEN", str(exc))

    @app.exception_handler(ReceiptError)
    async def receipt_error(request: Request, exc: ReceiptError):
        return problem(request, exc.status, exc.code, exc.message)
