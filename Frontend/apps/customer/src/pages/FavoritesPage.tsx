/** Favoris : liste relue à l'API (prix et disponibilité actuels), produit retiré signalé, état vide. */
import React from 'react';
import { View } from 'react-native';
import { router } from 'expo-router';
import { Button, EmptyState, ErrorState, LoadingList, Notice, Screen, Text, useBreakpoint, useLang } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import { ApiError, describeError } from '@reloop/api-client';
import { useAuth } from '@reloop/auth';
import { useFavorites } from '../contexte/FavoritesProvider';
import { useShopProductsByIds } from '../services/queries';
import { ProductCard } from '../components/CatalogUi';
import { SignInGate } from '../components/Common';

/** Liste des favoris : les produits sont relus à l'API (nom, prix et disponibilité actuels) ; un produit retiré du catalogue est signalé, pas silencieusement perdu. */
export default function Favorites() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { status } = useAuth();
  const bp = useBreakpoint();
  const { ids, ready, toggle } = useFavorites();
  const { query, byId, isGone } = useShopProductsByIds(ids);
  const loaded = ids.flatMap((id) => byId.get(id) ?? []);
  const gone = ids.filter(isGone);
  const missing = gone.length;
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
      {missing > 0 ? <Button testID="favorites-remove-missing" label="Retirer de ma liste" variant="ghost" onPress={() => gone.forEach(toggle)} /> : null}
      {query.isLoading ? <LoadingList rows={2} /> : null}
      {query.isError ? <ErrorState testID="favorites-error" message={describeError(query.error)} correlationId={query.error instanceof ApiError ? query.error.correlationId : undefined} onRetry={() => void query.refetch()} /> : null}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg }}>
        {loaded.map((p) => (
          <View key={p.productId} style={{ width: cols === 1 ? '100%' : cols === 2 ? '48.5%' : '31.5%' }}>
            <ProductCard product={p} availability={p.availability} />
          </View>
        ))}
      </View>
    </Screen>
  );
}
