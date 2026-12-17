/** Contexte d'authentification : session en mémoire, refresh, connexion et déconnexion Keycloak ; les mots de passe ne passent jamais par l'application. */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Platform } from 'react-native';
import * as oidc from './oidc';
import { decodeJwtPayload, type Tokens } from './types';

export interface User { sub: string; username?: string; roles: string[] }
interface AuthValue {
  status: 'loading' | 'signedOut' | 'signedIn';
  user: User | null;
  signIn: (returnTo?: string) => Promise<void>;
  /** Ouvre l'inscription Keycloak (web) ; en natif, la page de connexion, qui propose l'inscription. */
  signUp: (returnTo?: string) => Promise<void>;
  signOut: () => Promise<void>;
  getAccessToken: () => Promise<string | null>;
  /** Renouvelle la session ; faux si elle est terminée (l'appelant doit alors reconnecter l'utilisateur). */
  renew: () => Promise<boolean>;
  completeWebLogin: (tokens: Tokens) => void;
  error: string | null;
}

const Ctx = createContext<AuthValue | null>(null);
export const useAuth = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useAuth hors AuthProvider');
  return v;
};

function userFrom(t: Tokens | null): User | null {
  if (!t) return null;
  const id = decodeJwtPayload(t.idToken ?? t.accessToken);
  const access = decodeJwtPayload(t.accessToken);
  // Les rôles servent UNIQUEMENT à adapter l'affichage ; chaque service les revérifie sur le jeton (un bouton masqué n'est pas un contrôle).
  const roles = Array.isArray(access.roles) ? (access.roles as string[]) : [];
  return { sub: String(id.sub ?? access.sub ?? ''), username: id.preferred_username as string | undefined, roles };
}

/**
 * Jetons EN MÉMOIRE (useRef) : jamais dans localStorage. Renouvellement en « single-flight » : plusieurs requêtes qui
 * expirent ensemble ne déclenchent qu'un seul refresh, sans boucle. Un refresh refusé met fin à la session localement.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const tokens = useRef<Tokens | null>(null);
  const refreshing = useRef<Promise<boolean> | null>(null);
  const [status, setStatus] = useState<AuthValue['status']>('loading');
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);

  const apply = useCallback(async (t: Tokens | null) => {
    tokens.current = t;
    setUser(userFrom(t));
    setStatus(t ? 'signedIn' : 'signedOut');
    if (t) { oidc.sessionFlag.set(); await oidc.saveRefreshToken(t.refreshToken); }
  }, []);

  const clearLocal = useCallback(async () => {
    tokens.current = null;
    setUser(null);
    setStatus('signedOut');
    oidc.sessionFlag.clear();
    await oidc.saveRefreshToken(undefined); // nettoyage du cache utilisateur
  }, []);

  const renew = useCallback((): Promise<boolean> => {
    refreshing.current ??= (async () => {
      const rt = tokens.current?.refreshToken ?? (await oidc.loadRefreshToken());
      if (!rt) return false;
      try {
        const next = await oidc.refresh(rt);
        await apply({ ...next, idToken: next.idToken ?? tokens.current?.idToken });
        return true;
      } catch {
        await clearLocal(); // refresh refusé : session terminée
        return false;
      }
    })().finally(() => { refreshing.current = null; });
    return refreshing.current;
  }, [apply, clearLocal]);

  const getAccessToken = useCallback(async () => {
    const t = tokens.current;
    if (!t) return null;
    if (t.expiresAt - Date.now() < 30_000 && (await renew())) return tokens.current?.accessToken ?? null;
    return t.expiresAt > Date.now() ? t.accessToken : null;
  }, [renew]);

  // Restauration au démarrage : natif = refresh token du stockage sécurisé ; web = tentative silencieuse (prompt=none) si une session existait.
  useEffect(() => {
    (async () => {
      if (Platform.OS === 'web') {
        const onCallback = window.location.pathname.startsWith('/auth/callback');
        if (onCallback) return; // la route de callback termine la connexion
        if (oidc.sessionFlag.has() && !sessionStorage.getItem('reloop.silentTried')) {
          sessionStorage.setItem('reloop.silentTried', '1'); // une seule tentative par chargement : pas de boucle de redirection
          await oidc.start({ silent: true, returnTo: window.location.pathname + window.location.search });
          return;
        }
        sessionStorage.removeItem('reloop.silentTried');
        setStatus('signedOut');
      } else {
        setStatus((await renew()) ? 'signedIn' : 'signedOut');
      }
    })().catch((e) => { setError(String(e?.message ?? e)); setStatus('signedOut'); });
  }, [renew]);

  const signIn = useCallback(async (returnTo?: string, register = false) => {
    setError(null);
    try {
      const r = (await oidc.start({ register, returnTo: returnTo ?? (Platform.OS === 'web' ? window.location.pathname + window.location.search : '/') } as { returnTo: string })) as Tokens | 'redirected' | null;
      if (r && r !== 'redirected') await apply(r); // natif : jetons obtenus ; null = annulé
    } catch (e) {
      setError((e as Error).message);
    }
  }, [apply]);

  const signUp = useCallback((returnTo?: string) => signIn(returnTo, true), [signIn]);

  const signOut = useCallback(async () => {
    const t = tokens.current;
    await clearLocal();
    sessionStorage?.removeItem?.('reloop.silentTried');
    await oidc.signOut(t).catch(() => {});
  }, [clearLocal]);

  const value = useMemo<AuthValue>(() => ({ status, user, signIn: (returnTo?: string) => signIn(returnTo), signUp, signOut, getAccessToken, renew, completeWebLogin: (t) => { void apply(t); }, error }),
    [status, user, signIn, signUp, signOut, getAccessToken, renew, apply, error]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
