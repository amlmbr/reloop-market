/** Types et utilitaires communs : jetons, erreurs OIDC, lecture du JWT, redirection interne sûre. */
export interface Tokens {
  accessToken: string;
  refreshToken?: string;
  idToken?: string;
  /** Instant d'expiration de l'access token (ms depuis epoch). */
  expiresAt: number;
}

/** Échec de connexion côté fournisseur (ex. login_required lors d'une restauration silencieuse, access_denied si annulé). */
export class OidcError extends Error {
  code: string;
  silent: boolean;
  constructor(code: string, silent = false, message?: string) {
    super(message ?? code);
    this.name = 'OidcError';
    this.code = code;
    this.silent = silent;
  }
}

/** Chemin de retour interne uniquement (jamais d'URL externe : pas de redirection ouverte). */
export function safeReturnTo(p: string | null | undefined): string {
  return p && p.startsWith('/') && !p.startsWith('//') && !p.includes('://') ? p : '/';
}

export function decodeJwtPayload(jwt: string): Record<string, unknown> {
  try {
    const b64 = jwt.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    const json = decodeURIComponent(
      atob(b64).split('').map((c) => '%' + c.charCodeAt(0).toString(16).padStart(2, '0')).join(''));
    return JSON.parse(json);
  } catch {
    return {};
  }
}
