/** API publique du package d'authentification OIDC (Authorization Code + PKCE). */
export { AuthProvider, useAuth, type User } from './AuthProvider';
export { configureAuth, type AuthConfig } from './config';
export { OidcError, safeReturnTo, decodeJwtPayload, type Tokens } from './types';
export * as oidc from './oidc';
