"""Corps des requêtes et des réponses de /v1/auth : champs inconnus refusés, aucun mot de passe."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class CodeExchange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(max_length=100)
    code: str = Field(min_length=1, max_length=2048)
    code_verifier: str = Field(min_length=43, max_length=128)  # bornes de la RFC 7636
    redirect_uri: str = Field(max_length=500)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(max_length=100)
    refresh_token: str = Field(min_length=1, max_length=8192)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    refresh_token: str | None = None
    refresh_expires_in: int | None = None
    id_token: str | None = None
    scope: str | None = None
