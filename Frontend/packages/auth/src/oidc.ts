/**
 * Connexion OIDC NATIVE (Android / iOS) : Authorization Code + PKCE S256 dans le navigateur système (page Keycloak),
 * retour par le schéma d'URL `reloopcustomer://auth/callback`. Le refresh token persistant est conservé dans le stockage
 * sécurisé de l'appareil (Keychain / Keystore) ; l'access token reste en mémoire. À la déconnexion, tout est effacé.
 *
 * ÉTAT : écrit mais NON EXÉCUTÉ sur appareil ni émulateur (aucun n'est disponible dans l'environnement de développement).
 * Prérequis connu : une IP LAN en HTTP échoue (cookies Keycloak « Secure »), voir docs/runbooks/keycloak.md.
 */
import * as AuthSession from 'expo-auth-session';
import * as SecureStore from 'expo-secure-store';
import * as WebBrowser from 'expo-web-browser';
import { authConfig as config } from './config';
import { OidcError, type Tokens } from './types';

WebBrowser.maybeCompleteAuthSession();
const REFRESH_KEY = 'reloop.refresh';
export const redirectUri = () => AuthSession.makeRedirectUri({ scheme: config.scheme, path: 'auth/callback' });
let discoveryCache: AuthSession.DiscoveryDocument | null = null;

async function discovery() {
  discoveryCache ??= await AuthSession.fetchDiscoveryAsync(config.issuer);
  return discoveryCache;
}

function toTokens(r: AuthSession.TokenResponse): Tokens {
  return { accessToken: r.accessToken, refreshToken: r.refreshToken ?? undefined, idToken: r.idToken ?? undefined, expiresAt: Date.now() + (r.expiresIn ?? 300) * 1000 };
}

export async function start(opts: { silent?: boolean; returnTo?: string } = {}): Promise<Tokens | null> {
  const d = await discovery();
  const req = new AuthSession.AuthRequest({
    clientId: config.clientIdMobile, redirectUri: redirectUri(), scopes: ['openid'],
    responseType: AuthSession.ResponseType.Code, usePKCE: true, extraParams: opts.silent ? { prompt: 'none' } : {},
  });
  const res = await req.promptAsync(d); // state et PKCE vérifiés par la bibliothèque
  if (res.type === 'cancel' || res.type === 'dismiss') return null; // connexion annulée : pas une erreur
  if (res.type !== 'success') throw new OidcError(res.type === 'error' ? res.error?.code ?? 'error' : res.type, !!opts.silent);
  const r = await AuthSession.exchangeCodeAsync(
    { clientId: config.clientIdMobile, code: res.params.code, redirectUri: redirectUri(), extraParams: { code_verifier: req.codeVerifier ?? '' } }, d);
  return toTokens(r);
}

export async function handleCallback(_params?: Record<string, string | undefined>): Promise<{ tokens: Tokens; returnTo: string }> { throw new OidcError('unsupported', false, 'Le retour de connexion est géré par la bibliothèque sur mobile.'); }

export async function refresh(refreshToken: string): Promise<Tokens> {
  const d = await discovery();
  return toTokens(await AuthSession.refreshAsync({ clientId: config.clientIdMobile, refreshToken }, d));
}

export async function signOut(tokens: Tokens | null): Promise<void> {
  const d = await discovery();
  if (d.endSessionEndpoint && tokens?.idToken) {
    const q = new URLSearchParams({ client_id: config.clientIdMobile, id_token_hint: tokens.idToken, post_logout_redirect_uri: `${config.scheme}://auth/logout` });
    await WebBrowser.openAuthSessionAsync(`${d.endSessionEndpoint}?${q}`, `${config.scheme}://auth/logout`);
  }
}

export const sessionFlag = { set: () => {}, clear: () => {}, has: () => false };
export const loadRefreshToken = async (): Promise<string | null> => SecureStore.getItemAsync(REFRESH_KEY);
export const saveRefreshToken = async (t: string | undefined): Promise<void> => {
  if (t) await SecureStore.setItemAsync(REFRESH_KEY, t); else await SecureStore.deleteItemAsync(REFRESH_KEY);
};
