"""Erreurs métier d'insights-service : indépendantes du cadre HTTP (la couche services ne connaît pas FastAPI) ; traduites en Problem par app/exceptions/handlers.py."""


class AppError(Exception):
    status = 500
    code = "ERROR"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFound(AppError):
    status, code = 404, "NOT_FOUND"


class Forbidden(AppError):
    status, code = 403, "FORBIDDEN"


class Conflict(AppError):
    status, code = 409, "CONFLICT"


class Invalid(AppError):
    status, code = 422, "VALIDATION_ERROR"
