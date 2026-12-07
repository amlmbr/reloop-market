/** Favoris : liste relue à l'API (prix et disponibilité actuels), produit retiré signalé, état vide. */
import React from 'react';
import { View } from 'react-native';
import { router } from 'expo-router';
import { useQueries } from '@tanstack/react-query';
import { Button, EmptyState, LoadingList, Notice, Screen, Text, useBreakpoint } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import type { Product } from '@reloop/shared-types';
import { useAuth } from '@reloop/auth';
import { useApi } from '../../src/api';
import { useFavorites } from '../../src/favorites';
import { useAvailability } from '../../src/queries';
import { ProductCard } from '../../src/catalog-ui';
import { SignInGate } from '../../src/components';

/** Liste des favoris : les produits sont relus à l'API (nom, prix et disponibilité actuels) ; un produit retiré du catalogue est signalé, pas silencieusement perdu. */
export default function Favorites() {
  const { status } = useAuth();
  const api = useApi();
  const bp = useBreakpoint();
  const { ids, ready } = useFavorites();
  const products = useQueries({ queries: ids.map((id) => ({ queryKey: ['product', id], queryFn: () => api.product(id), enabled: status === 'signedIn', staleTime: 5_000, retry: false })) });
  const loaded = products.map((q) => q.data).filter((p): p is Product => !!p);
  const avail = useAvailability(loaded.map((p) => p.productId));
  const byId = new Map((avail.data ?? []).map((a) => [a.product_id, a]));
  const missing = products.filter((q) => q.isError).length;
  const cols = bp === 'phone' ? 1 : bp === 'tablet' ? 2 : 3;

  if (!ready) return <Screen><LoadingList rows={2} testID="favorites-loading" /></Screen>;
  if (ids.length === 0) {
    return <Screen testID="favorites"><EmptyState testID="favorites-empty" title="Aucun favori pour le moment" hint="Touchez le cœur d'une référence pour la retrouver ici. Votre liste est conservée sur cet appareil."
      action={<Button label="Parcourir le catalogue" onPress={() => router.navigate('/catalog')} />} /></Screen>;
  }
  if (status !== 'signedIn') return <Screen testID="favorites"><SignInGate what="Vos favoris sont conservés sur cet appareil ; connectez-vous pour voir les références, leurs prix et leur disponibilité." /></Screen>;
  return (
    <Screen testID="favorites" scroll>
      <Text variant="small" muted testID="favorites-count">{ids.length} favori{ids.length > 1 ? 's' : ''}</Text>
      {missing > 0 ? <Notice testID="favorites-missing" tone="warning">{`${missing} référence${missing > 1 ? 's' : ''} n'est plus consultable (retirée du catalogue ou indisponible). Elle reste dans votre liste tant que vous ne la retirez pas.`}</Notice> : null}
      {products.some((q) => q.isLoading) ? <LoadingList rows={2} /> : null}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg }}>
        {loaded.map((p) => (
          <View key={p.productId} style={{ width: cols === 1 ? '100%' : cols === 2 ? '48.5%' : '31.5%' }}>
            <ProductCard product={p} availability={byId.get(p.productId)} />
          </View>
        ))}
      </View>
    </Screen>
  );
}
