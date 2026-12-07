/** Route de retour OIDC de la boutique (Keycloak). */
import React, { useEffect, useRef, useState } from 'react';
import { Platform, View } from 'react-native';
import { router, useGlobalSearchParams } from 'expo-router';
import { Button, EmptyState } from '@reloop/ui';
import { colors } from '@reloop/design-tokens';
import { oidc } from '@reloop/auth';
import { OidcError, safeReturnTo } from '@reloop/auth';
import { useAuth } from '@reloop/auth';

/** Retour de Keycloak (web) : vérifie state, échange le code avec le code_verifier PKCE, puis retourne vers la page d'origine. */
export default function AuthCallback() {
  const params = useGlobalSearchParams<Record<string, string>>();
  const { completeWebLogin } = useAuth();
  const [failure, setFailure] = useState<string | null>(null);
  const done = useRef(false);

  useEffect(() => {
    if (done.current) return;
    done.current = true;
    if (Platform.OS !== 'web') { router.replace('/'); return; }
    oidc.handleCallback(params as Record<string, string>).then((r) => {
      sessionStorage.removeItem('reloop.silentTried');
      completeWebLogin(r.tokens);
      router.replace(safeReturnTo(r.returnTo) as never);
    }).catch((e: unknown) => {
      if (e instanceof OidcError && e.silent) { // restauration silencieuse impossible (pas de session SSO) : on reste déconnecté, sans bruit
        oidc.sessionFlag.clear();
        router.replace('/');
        return;
      }
      const code = e instanceof OidcError ? e.code : '';
      setFailure(code === 'access_denied' ? 'Connexion annulée.' : e instanceof Error ? e.message : 'La connexion a échoué.');
    });
  }, [params, completeWebLogin]);

  return (
    <View style={{ flex: 1, backgroundColor: colors.bg, justifyContent: 'center' }}>
      {failure
        ? <EmptyState testID="callback-error" title="Connexion impossible" hint={failure} action={<Button label="Retour à l'accueil" onPress={() => router.replace('/')} />} />
        : <EmptyState testID="callback-loading" title="Connexion en cours…" />}
    </View>
  );
}
