"""Règles d'auth-service : façade devant Keycloak. Il ne voit JAMAIS de mot de passe (connexion sur la page Keycloak, PKCE S256),
ne signe aucun jeton et n'accorde aucun droit : chaque service métier revalide le jeton et décide."""
from __future__ import annotations

from urllib.parse import urlencode

from ..clients import KeycloakClient
from ..core.config import Settings
from ..exceptions import AuthApiError
from ..schemas import CodeExchange, RefreshRequest, TokenResponse

ROLES = {
    "admin": "administration complète de la plateforme",
    "catalog_manager": "création et mise à jour du catalogue",
    "analyst": "lecture des indicateurs et des rapports",
    "logistics": "stock, exemplaires, contrôles qualité, expédition",
    "sales": "clients commerciaux et commandes",
    "customer": "boutique : ses propres commandes et réparations (rôle par défaut)",
    "service_account": "appels entre services (jeton technique)",
}


class AuthService:
    def __init__(self, settings: Settings, keycloak: KeycloakClient):
        self.settings, self.keycloak = settings, keycloak

    def configuration(self) -> dict:
        oidc = f"{self.settings.issuer}/protocol/openid-connect"
        return {
            "issuer": self.settings.issuer,
            "authorization_endpoint": f"{oidc}/auth",
            "jwks_uri": f"{oidc}/certs",
            "audience": self.settings.audience,
            "code_challenge_method": "S256",
            "scope": "openid",
            "clients": [{"client_id": c, "redirect_uri": u} for c, u in self.settings.clients.items()],
        }

    def authorization_url(self, client_id: str, redirect_uri: str, state: str, code_challenge: str) -> str:
        self._check_client(client_id, redirect_uri)
        query = urlencode({"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": "openid",
                           "state": state, "code_challenge": code_challenge, "code_challenge_method": "S256"})
        return f"{self.configuration()['authorization_endpoint']}?{query}"

    def exchange(self, body: CodeExchange) -> TokenResponse:
        self._check_client(body.client_id, body.redirect_uri)
        return self._tokens({"grant_type": "authorization_code", "client_id": body.client_id, "code": body.code,
                             "code_verifier": body.code_verifier, "redirect_uri": body.redirect_uri})

    def refresh(self, body: RefreshRequest) -> TokenResponse:
        self._check_client(body.client_id)
        return self._tokens({"grant_type": "refresh_token", "client_id": body.client_id, "refresh_token": body.refresh_token})

    def logout(self, body: RefreshRequest) -> None:
        """Ferme la session Keycloak. Rejouable : une session déjà fermée (`invalid_grant`) donne le même résultat."""
        self._check_client(body.client_id)
        response = self.keycloak.post("logout", {"client_id": body.client_id, "refresh_token": body.refresh_token})
        if response.status_code >= 400 and _error(response) != "invalid_grant":
            raise AuthApiError(400, "LOGOUT_REFUSED", "déconnexion refusée par le serveur d'identité")

    def _tokens(self, form: dict[str, str]) -> TokenResponse:
        response = self.keycloak.post("token", form)
        if response.status_code != 200:
            # Le détail de Keycloak n'est pas relayé : il suffit de savoir que le code ou le refresh token n'est plus utilisable.
            raise AuthApiError(400, "INVALID_GRANT", "code ou refresh token refusé : reconnectez-vous")
        return TokenResponse.model_validate(response.json())

    def _check_client(self, client_id: str, redirect_uri: str | None = None) -> None:
        if client_id not in self.settings.clients:
            raise AuthApiError(400, "UNKNOWN_CLIENT", "client inconnu")
        if redirect_uri is not None and redirect_uri != self.settings.clients[client_id]:
            raise AuthApiError(400, "REDIRECT_URI_MISMATCH", "adresse de retour non autorisée pour ce client")


def _error(response) -> str | None:
    try:
        return response.json().get("error")
    except ValueError:
        return None
