/** Configuration OIDC PUBLIQUE de l'application hôte (aucun secret : client public, PKCE). Appelée une fois au démarrage. */
export interface AuthConfig { issuer: string; clientIdWeb: string; clientIdMobile: string; scheme: string }

export const authConfig: AuthConfig = { issuer: '', clientIdWeb: '', clientIdMobile: '', scheme: '' };

export function configureAuth(c: AuthConfig) {
  Object.assign(authConfig, c);
}
