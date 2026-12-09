/** Racine de la boutique : fournisseurs (auth, API, panier, favoris) et coque responsive autour de la pile de routes. */
import React from 'react';
import { Stack, router, usePathname } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { colors } from '@reloop/design-tokens';
import { AuthProvider, configureAuth, useAuth } from '@reloop/auth';
import { installTheme } from '@reloop/ui';
import { FloatingReserveContext, ResponsiveAppShell } from '@reloop/ui';
import { ApiProvider } from '../src/api/ApiProvider';
import { CartProvider, useCart } from '../src/contexte/CartProvider';
import { FavoritesProvider, useFavorites } from '../src/contexte/FavoritesProvider';
import { customerNav, routeInfo } from '../src/components/navigation';
import { config } from '../src/api/config';
import { AssistantLauncher, ASSISTANT_RESERVE } from '../src/components/AssistantPanel';

installTheme();   // thème clair / sombre : variables CSS + choix mémorisé, avant le premier rendu
configureAuth({ issuer: config.issuer, clientIdWeb: config.clientIdWeb, clientIdMobile: config.clientIdMobile, scheme: config.scheme });

/** Coque responsive : barre latérale (bureau), rail (tablette), barre inférieure + tiroir (téléphone), alimentée par une seule configuration (src/nav.ts). */
function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { count } = useCart();
  const favorites = useFavorites();
  const { status, user, signIn, signOut } = useAuth();
  const info = routeInfo(path);
  return (
    <ResponsiveAppShell
      brand={{ name: 'ReLoop Market', tagline: 'Boutique et réparations' }}
      items={customerNav(count, favorites.count)}
      pathname={path}
      title={info.title}
      showBack={info.child}
      onBack={() => (router.canGoBack() ? router.back() : router.replace('/'))}
      onNavigate={(href) => router.navigate(href as never)}
      user={status === 'signedIn' ? { name: user?.username ?? 'Compte connecté' } : null}
      onSignIn={status === 'signedOut' ? () => void signIn() : undefined}
      onSignOut={status === 'signedIn' ? () => void signOut() : undefined}
      signInTestID="shell-signin" signOutTestID="shell-signout" userTestID="shell-user"
      search={{ placeholder: 'Rechercher une pièce', testID: 'topbar-search', onSubmit: (q) => router.navigate((q ? { pathname: '/catalog', params: { q } } : '/catalog') as never) }}
    >
      <FloatingReserveContext.Provider value={status === 'signedIn' ? ASSISTANT_RESERVE : 0}>{children}</FloatingReserveContext.Provider>
      <AssistantLauncher />
    </ResponsiveAppShell>
  );
}

export default function RootLayout() {
  const path = usePathname();
  const stack = (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg } }}>
      <Stack.Screen name="(tabs)" />
      <Stack.Screen name="auth/callback" />
    </Stack>
  );
  return (
    <AuthProvider>
      <ApiProvider>
        <CartProvider>
          <FavoritesProvider>
            <StatusBar style="dark" />
            {path.startsWith('/auth/callback') ? stack : <Shell>{stack}</Shell>}
          </FavoritesProvider>
        </CartProvider>
      </ApiProvider>
    </AuthProvider>
  );
}
