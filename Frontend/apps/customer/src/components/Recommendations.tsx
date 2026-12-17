/**
 * Rail « Pour votre atelier » (innovation A4, V1 contenu + règles). Les pièces affichées sont ÉLIGIBLES (compatibles, publiées, avec un exemplaire contrôlé en stock) : une pièce
 * incompatible n'apparaît jamais. Chaque carte dit POURQUOI elle est proposée (raisons calculées, pas rédigées par un modèle). Sans historique, on ne devine rien : on demande un besoin.
 */
import React from 'react';
import { View } from 'react-native';
import { router } from 'expo-router';
import { useQueries, useQuery } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, ErrorState, LoadingList, Text, formatMoney, t } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import { useAuth } from '@reloop/auth';
import { useApi } from '../api/ApiProvider';
import { useCart } from '../contexte/CartProvider';

export function WorkshopRail({ enabled, equipmentModel }: { enabled: boolean; equipmentModel?: string | null }) {
  const api = useApi();
  const q = useQuery({
    queryKey: ['part-recs', 'workshop', equipmentModel ?? null], enabled, retry: false,
    queryFn: () => api.partRecommendations({ context: 'workshop', equipmentModel: equipmentModel ?? undefined, limit: 6 }),
  });
  return (
    <View testID="workshop-rail" style={{ gap: spacing.sm }}>
      <Text variant="heading">Pour votre atelier</Text>
      {q.isLoading ? <LoadingList rows={2} testID="rail-loading" /> : q.isError ? (
        <ErrorState testID="rail-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
      ) : q.data && q.data.items.length === 0 ? (
        <Text muted testID="rail-empty">{q.data.message ?? "Aucune pièce disponible et compatible pour l'instant."}</Text>
      ) : (
        <View style={{ gap: spacing.sm }}>
          {q.data?.items.map((i) => (
            <Card key={i.product_id} testID="rail-item" accessibilityLabel={t(`${i.name}`)} onPress={() => router.push({ pathname: '/product/[id]', params: { id: String(i.product_id) } })} style={{ gap: spacing.xs }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                <Text variant="heading" style={{ flexShrink: 1 }}>{i.name}</Text>
                <Text style={{ fontVariant: ['tabular-nums'] }}>{formatMoney(i.price_cents ?? 0)}</Text>
              </View>
              <View style={{ flexDirection: 'row', gap: spacing.xs, flexWrap: 'wrap' }}>
                {i.compatibility_validated === false ? <Badge label="Compatibilité à vérifier" tone="warning" /> : i.compatibility_validated ? <Badge label="Compatibilité validée" tone="success" /> : null}
                {i.unit_grade ? <Badge label={`Grade ${i.unit_grade}`} tone="info" /> : null}
              </View>
              <Text variant="caption" muted testID="rail-reasons">{(i.reasons ?? []).join(' · ')}</Text>
            </Card>
          ))}
          <Text variant="caption" muted testID="rail-note">Sélection par règles (version {q.data?.model_version}) : le classement n'est pas une probabilité de compatibilité.</Text>
        </View>
      )}
    </View>
  );
}

/**
 * « Souvent acheté avec » : un modèle appris sur des paniers (SIMULÉS dans cette démonstration) classe des produits compatibles et en stock.
 * Les remises viennent d'orders-service, qui calcule aussi le prix facturé. Rien à proposer : la section n'apparaît pas.
 * `afterPurchase` : la remise affichée est vérifiée par un devis, car elle ne vaut qu'une fois dans les 30 jours.
 */
export function BoughtTogether({ productIds, names, main, afterPurchase }: {
  productIds: number[]; names: Record<number, string>; afterPurchase?: boolean;
  main?: { productId: number; sku: string; name: string; priceCents: number };
}) {
  const api = useApi();
  const signedIn = useAuth().status === 'signedIn';
  const { lines, add } = useCart();
  const ids = [...new Set(productIds)].sort((a, b) => a - b).slice(0, 50);
  const q = useQuery({ queryKey: ['basket-recs', ids], enabled: signedIn && ids.length > 0, retry: false, queryFn: () => api.basketRecommendations(ids, 4) });
  const items = q.data?.items ?? [];
  const checks = useQueries({
    queries: (afterPurchase ? items : []).map((i) => ({
      queryKey: ['quote', [{ product_id: i.product_id, quantity: 1 }]], retry: false,
      queryFn: () => api.quote([{ product_id: i.product_id, quantity: 1 }]),
    })),
  });

  if (!signedIn || ids.length === 0) return null;
  if (q.isLoading) return <LoadingList rows={1} testID="together-loading" />;
  if (q.isError) return <ErrorState testID="together-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  if (items.length === 0) return null;

  return (
    <View testID="bought-together" style={{ gap: spacing.sm }}>
      <Text variant="heading" accessibilityRole="header">{afterPurchase ? 'Pour compléter votre achat' : 'Souvent acheté avec'}</Text>
      {items.map((i, n) => {
        const line = checks[n]?.data?.lines[0];
        const percent = afterPurchase ? line?.discount_percent ?? 0 : i.discount_percent ?? 0;
        const price = percent > 0 ? (afterPurchase ? line!.unit_price_cents : i.discounted_price_cents!) : i.price_cents;
        const inCart = lines.some((l) => l.productId === i.product_id);
        const addBoth = percent > 0 && main && !lines.some((l) => l.productId === main.productId);   // sans remise : seulement le produit choisi
        const withName = i.with_product_id ? names[i.with_product_id] : undefined;
        return (
          <Card key={i.product_id} testID={`together-item-${i.product_id}`} style={{ gap: spacing.xs }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
              <Text variant="heading" style={{ flexShrink: 1 }}>{i.name}</Text>
              <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'baseline' }}>
                {percent > 0 ? <Text variant="small" muted style={{ textDecorationLine: 'line-through' }}>{formatMoney(i.price_cents)}</Text> : null}
                <Text variant="heading" style={{ fontVariant: ['tabular-nums'] }}>{formatMoney(price)}</Text>
              </View>
            </View>
            {percent > 0 ? (
              <Badge testID={`together-discount-${i.product_id}`} tone="success"
                label={afterPurchase ? `−${percent} % pendant 30 jours après votre achat` : `−${percent} % avec ${withName ?? 'ce panier'}`} />
            ) : null}
            {i.shared_equipment_models?.length ? <Text variant="caption" muted>Compatible avec le même équipement : {i.shared_equipment_models.join(', ')}</Text> : null}
            {i.estimated ? <Text variant="caption" muted>Nouvelle référence : proposition estimée à partir de pièces semblables.</Text> : null}
            <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
              <Button testID={`together-add-${i.product_id}`} variant="secondary" disabled={inCart}
                label={inCart ? 'Déjà au panier' : addBoth ? 'Ajouter les deux au panier' : 'Ajouter au panier'}
                accessibilityLabel={inCart ? `${i.name} est déjà au panier` : addBoth ? `Ajouter ${main.name} et ${i.name} au panier` : `Ajouter ${i.name} au panier`}
                onPress={() => {
                  if (addBoth) add(main);
                  add({ productId: i.product_id, sku: i.sku, name: i.name, priceCents: i.price_cents });
                }} />
              <Button label="Voir la fiche" variant="ghost" accessibilityLabel={`Voir la fiche de ${i.name}`} onPress={() => router.push({ pathname: '/product/[id]', params: { id: String(i.product_id) } })} />
            </View>
          </Card>
        );
      })}
      <Text variant="caption" muted testID="together-note">Suggestions d'un modèle appris sur des paniers d'achat simulés (démonstration). Le prix facturé est calculé par le serveur.</Text>
    </View>
  );
}
