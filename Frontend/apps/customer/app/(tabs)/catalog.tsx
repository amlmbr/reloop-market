/** Catalogue : grille adaptative, filtres (panneau ou feuille), tri et pagination exécutés par l'API. */
import React, { useEffect, useState } from 'react';
import { FlatList, View } from 'react-native';
import { useLocalSearchParams } from 'expo-router';
import { ApiError, describeError } from '@reloop/api-client';
import { AccessibleDialog, Button, EmptyState, ErrorState, LoadingList, Screen, Text, TextField, useBreakpoint } from '@reloop/ui';
import { borders, colors, radii, spacing } from '@reloop/design-tokens';
import type { Category, ProductSort, Sector } from '@reloop/shared-types';
import { SignInGate } from '../../src/components';
import { ProductCard, ProductFilters } from '../../src/catalog-ui';
import { useAuth } from '@reloop/auth';
import { useAvailability, useProducts } from '../../src/queries';
import { AskAssistantButton } from '../../src/assistant/AssistantPanel';

const PAGE_SIZE = 8;
const CARD_MIN = 240;
const GAP = spacing.lg;

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

export default function Catalog() {
  const { status } = useAuth();
  const bp = useBreakpoint();
  const params = useLocalSearchParams<{ category?: string; q?: string; sector?: string }>();
  const [search, setSearch] = useState(params.q ?? '');
  const [category, setCategory] = useState<Category | undefined>(params.category as Category | undefined);
  const [sector, setSector] = useState<Sector | undefined>(params.sector as Sector | undefined);
  const [sort, setSort] = useState<ProductSort>('NAME_ASC');
  const [page, setPage] = useState(1);
  const [sheet, setSheet] = useState(false);
  const [width, setWidth] = useState(0);
  const debounced = useDebounced(search, 300);
  useEffect(() => { if (params.category) setCategory(params.category as Category); }, [params.category]);
  useEffect(() => { if (params.sector) setSector(params.sector as Sector); }, [params.sector]);
  useEffect(() => { if (params.q !== undefined) setSearch(params.q); }, [params.q]);
  useEffect(() => setPage(1), [debounced, category, sector, sort]);

  const q = useProducts({ search: debounced, category, sector, sort, page, pageSize: PAGE_SIZE });
  const ids = q.data?.items.map((p) => p.productId) ?? [];
  const avail = useAvailability(ids);
  const byId = new Map((avail.data ?? []).map((a) => [a.product_id, a]));
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.pageSize)) : 1;
  const activeFilters = (category ? 1 : 0) + (sector ? 1 : 0) + (sort !== 'NAME_ASC' ? 1 : 0) + (search ? 1 : 0);
  const reset = () => { setSearch(''); setCategory(undefined); setSector(undefined); setSort('NAME_ASC'); };

  if (status !== 'signedIn') return <Screen><SignInGate what="Le catalogue est réservé aux professionnels connectés." /></Screen>;

  // Grille adaptative : autant de colonnes que la largeur disponible permet de cartes lisibles (≥ 240), de 1 à 4.
  const cols = Math.max(1, Math.min(4, Math.floor((width + GAP) / (CARD_MIN + GAP))));
  const filters = <ProductFilters category={category} sector={sector} sort={sort} onCategory={setCategory} onSector={setSector} onSort={setSort} onReset={reset} active={activeFilters} />;

  const results = q.isLoading ? <LoadingList testID="catalog-loading" /> : q.isError ? (
    <ErrorState testID="catalog-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
  ) : q.data && q.data.items.length === 0 ? (
    <EmptyState testID="catalog-empty" title="Aucune référence trouvée" hint="Modifiez la recherche ou les filtres, ou repartez de zéro."
      action={<Button testID="catalog-reset" label="Réinitialiser les filtres" variant="secondary" onPress={reset} />} />
  ) : (
    <>
      <AskAssistantButton testID="ask-assistant-catalog" prompt="Aide-moi à trouver une pièce pour mon équipement" context="Catalogue" label="Chercher avec l'assistant" />
      <Text variant="small" muted testID="catalog-count">{q.data?.total} référence{(q.data?.total ?? 0) > 1 ? 's' : ''} · page {page} sur {pages}</Text>
      <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
        <FlatList
          key={cols}
          data={q.data?.items ?? []}
          keyExtractor={(p) => String(p.productId)}
          numColumns={cols}
          scrollEnabled={false}
          columnWrapperStyle={cols > 1 ? { gap: GAP } : undefined}
          contentContainerStyle={{ gap: GAP }}
          renderItem={({ item: p }) => <View style={{ flex: 1, maxWidth: cols > 1 ? undefined : '100%' }}><ProductCard product={p} availability={byId.get(p.productId)} /></View>}
        />
      </View>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        <Button testID="page-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((p) => p - 1)} />
        <Text variant="small" muted>Page {page} / {pages}</Text>
        <Button testID="page-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((p) => p + 1)} />
      </View>
    </>
  );

  return (
    <Screen testID="catalog" scroll>
      <View style={{ flexDirection: 'row', gap: spacing.xl, alignItems: 'flex-start' }}>
        {bp === 'desktop' ? (
          <View testID="filters-panel" style={{ width: 248, gap: spacing.md, padding: spacing.lg, backgroundColor: colors.surface, borderWidth: borders.strong, borderColor: colors.borderStrong, borderRadius: radii.lg }}>
            <Text variant="heading">Filtres</Text>
            {filters}
          </View>
        ) : null}
        <View style={{ flex: 1, gap: spacing.lg, minWidth: 0 }}>
          <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'flex-end' }}>
            <TextField style={{ flex: 1 }} label="Rechercher une pièce" placeholder="Nom, référence ou description (ex. pompe)" value={search} onChangeText={setSearch} testID="catalog-search" returnKeyType="search" />
            {bp !== 'desktop' ? <Button testID="open-filters" label={activeFilters ? `Filtres (${activeFilters})` : 'Filtres'} variant="secondary" onPress={() => setSheet(true)} accessibilityLabel="Ouvrir les filtres" /> : null}
          </View>
          {results}
        </View>
      </View>
      {bp !== 'desktop' ? (
        <AccessibleDialog visible={sheet} onClose={() => setSheet(false)} title="Filtres" testID="filters-sheet"
          footer={<Button testID="filters-apply" label={q.data ? `Voir les ${q.data.total} références` : 'Appliquer'} onPress={() => setSheet(false)} />}>
          {filters}
        </AccessibleDialog>
      ) : null}
    </Screen>
  );
}
