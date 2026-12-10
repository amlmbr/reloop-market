"""Erreurs au format Problem (application/problem+json) avec identifiant de corrélation ; jamais de pile d'appel."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import AppError


def problem(request: Request, status: int, code: str, title: str, detail: str | None = None, headers: dict | None = None) -> JSONResponse:
    body = {"status": status, "code": code, "title": title, "correlation_id": getattr(request.state, "correlation_id", None)}
    if detail:
        body["detail"] = detail
    return JSONResponse(body, status_code=status, media_type="application/problem+json", headers=headers)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_exc(request: Request, exc: AppError):
        return problem(request, exc.status, exc.code, exc.message)

    @app.exception_handler(HTTPException)
    async def http_exc(request: Request, exc: HTTPException):
        codes = {401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND", 422: "VALIDATION_ERROR"}
        return problem(request, exc.status_code, codes.get(exc.status_code, "ERROR"), str(exc.detail), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_exc(request: Request, exc: RequestValidationError):
        return problem(request, 422, "VALIDATION_ERROR", "paramètre invalide", detail="; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()))
