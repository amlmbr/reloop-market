/**
 * Rail « Pour votre atelier » (innovation A4, V1 contenu + règles). Les pièces affichées sont ÉLIGIBLES (compatibles, publiées, avec un exemplaire contrôlé en stock) : une pièce
 * incompatible n'apparaît jamais. Chaque carte dit POURQUOI elle est proposée (raisons calculées, pas rédigées par un modèle). Sans historique, on ne devine rien : on demande un besoin.
 */
import React from 'react';
import { View } from 'react-native';
import { router } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Card, ErrorState, LoadingList, Text, formatMoney } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import { useApi } from './api';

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
            <Card key={i.product_id} testID="rail-item" accessibilityLabel={`${i.name}`} onPress={() => router.push({ pathname: '/product/[id]', params: { id: String(i.product_id) } })} style={{ gap: spacing.xs }}>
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
