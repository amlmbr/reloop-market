"""Appels à Keycloak (points de terminaison OpenID Connect). Aucune reprise automatique : un code et un refresh token ne servent qu'une fois."""
from __future__ import annotations

import httpx

from ..exceptions import AuthApiError


class KeycloakClient:
    def __init__(self, oidc_url: str, timeout: float = 5.0, transport: httpx.BaseTransport | None = None):
        self.http = httpx.Client(base_url=oidc_url + "/", timeout=timeout, transport=transport)

    def post(self, path: str, form: dict[str, str]) -> httpx.Response:
        try:
            response = self.http.post(path, data=form)
        except httpx.HTTPError as e:
            raise AuthApiError(503, "IDENTITY_UNAVAILABLE", "le serveur d'identité est injoignable") from e
        if response.status_code >= 500:
            raise AuthApiError(503, "IDENTITY_UNAVAILABLE", "le serveur d'identité est en erreur")
        return response

    def close(self) -> None:
        self.http.close()
