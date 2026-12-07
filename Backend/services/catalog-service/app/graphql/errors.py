"""Traduction des erreurs du domaine en erreurs GraphQL typées (extensions.code + correlation_id)."""
from __future__ import annotations

import functools

from strawberry.types import Info

from ..exceptions import Conflict, NotDeletable, NotFound, ValidationFailure
from .context import fail


def guard(fn):
    @functools.wraps(fn)
    async def wrapper(*args, info: Info, **kwargs):
        try:
            return await fn(*args, info=info, **kwargs)
        except ValidationFailure as e:
            raise fail("VALIDATION_ERROR", "; ".join(e.problems), info) from e
        except NotFound as e:
            raise fail("NOT_FOUND", f"référence introuvable : {e}", info) from e
        except Conflict as e:
            raise fail("CONFLICT", str(e), info) from e
        except NotDeletable as e:
            raise fail("NOT_DELETABLE", str(e), info) from e
    return wrapper
