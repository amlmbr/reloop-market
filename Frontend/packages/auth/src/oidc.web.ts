/**
 * Connexion OIDC pour le NAVIGATEUR : Authorization Code + PKCE S256 par redirection plein écran vers Keycloak.
 * L'application ne voit JAMAIS le mot de passe. state et code_verifier sont gardés en sessionStorage le temps de l'aller-retour
 * (valeurs à usage unique, sans valeur après l'échange) ; les JETONS ne sont jamais écrits dans un stockage persistant :
 * ils restent en mémoire (voir AuthProvider). Restauration après rechargement : redirection silencieuse `prompt=none`
 * (le cookie de session Keycloak suffit), jamais de jeton stocké.
 */
import * as AuthSession from 'expo-auth-session';
import { authConfig as config } from './config';
import { OidcError, safeReturnTo, type Tokens } from './types';

const KEY = 'reloop.oidc.pending';
export const redirectUri = () => `${window.location.origin}/auth/callback`;
let discoveryCache: AuthSession.DiscoveryDocument | null = null;

async function discovery() {
  discoveryCache ??= await AuthSession.fetchDiscoveryAsync(config.issuer);
  return discoveryCache;
}

function toTokens(r: AuthSession.TokenResponse): Tokens {
  return { accessToken: r.accessToken, refreshToken: r.refreshToken ?? undefined, idToken: r.idToken ?? undefined, expiresAt: Date.now() + (r.expiresIn ?? 300) * 1000 };
}

/** Langue choisie dans l'application (`reloop.lang`), transmise à Keycloak pour ses pages de connexion et d'inscription. */
function uiLocale(): 'fr' | 'en' {
  try { return JSON.parse(window.localStorage.getItem('reloop.lang') ?? '{}').lang === 'en' ? 'en' : 'fr'; } catch { return 'fr'; }
}

export async function start(opts: { silent?: boolean; returnTo?: string; register?: boolean } = {}): Promise<'redirected'> {
  const d = await discovery();
  const req = new AuthSession.AuthRequest({
    clientId: config.clientIdWeb, redirectUri: redirectUri(), scopes: ['openid'],
    responseType: AuthSession.ResponseType.Code, usePKCE: true, extraParams: { ui_locales: uiLocale(), ...(opts.silent ? { prompt: 'none' } : {}) },
  });
  const url = await req.makeAuthUrlAsync(d); // génère state, code_verifier et code_challenge (S256)
  sessionStorage.setItem(KEY, JSON.stringify({ verifier: req.codeVerifier, state: req.state, returnTo: safeReturnTo(opts.returnTo), silent: !!opts.silent }));
  // Inscription : page d'inscription de Keycloak (mêmes paramètres PKCE) ; le mot de passe est saisi chez Keycloak, jamais dans ReLoop.
  window.location.assign(opts.register ? url.replace('/protocol/openid-connect/auth?', '/protocol/openid-connect/registrations?') : url);
  return 'redirected';
}

export async function handleCallback(params: Record<string, string | undefined>): Promise<{ tokens: Tokens; returnTo: string }> {
  const raw = sessionStorage.getItem(KEY);
  sessionStorage.removeItem(KEY);
  const saved = raw ? (JSON.parse(raw) as { verifier: string; state: string; returnTo: string; silent: boolean }) : null;
  if (!saved) throw new OidcError('no_pending_login', false, 'Aucune connexion en cours : recommencez.');
  if (params.error) throw new OidcError(params.error, saved.silent, params.error_description);
  if (!params.code || params.state !== saved.state) throw new OidcError('invalid_state', saved.silent, 'Réponse de connexion invalide.');
  const d = await discovery();
  const r = await AuthSession.exchangeCodeAsync(
    { clientId: config.clientIdWeb, code: params.code, redirectUri: redirectUri(), extraParams: { code_verifier: saved.verifier } }, d);
  return { tokens: toTokens(r), returnTo: saved.returnTo };
}

export async function refresh(refreshToken: string): Promise<Tokens> {
  const d = await discovery();
  const r = await AuthSession.refreshAsync({ clientId: config.clientIdWeb, refreshToken }, d);
  return toTokens(r);
}

export async function signOut(tokens: Tokens | null): Promise<void> {
  const d = await discovery();
  if (!d.endSessionEndpoint) return;
  const q = new URLSearchParams({ client_id: config.clientIdWeb, post_logout_redirect_uri: `${window.location.origin}/` });
  if (tokens?.idToken) q.set('id_token_hint', tokens.idToken);
  window.location.assign(`${d.endSessionEndpoint}?${q}`);
}

/** Indicateur NON secret : « une session existait dans cet onglet », pour tenter la restauration silencieuse. */
export const sessionFlag = {
  set: () => sessionStorage.setItem('reloop.hadSession', '1'),
  clear: () => sessionStorage.removeItem('reloop.hadSession'),
  has: () => sessionStorage.getItem('reloop.hadSession') === '1',
};
export const loadRefreshToken = async (): Promise<string | null> => null; // web : jamais de refresh token persistant
export const saveRefreshToken = async (_t: string | undefined): Promise<void> => {};
