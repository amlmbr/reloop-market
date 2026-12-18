/** Fiche produit : « Faire réparer ou entretenir ». ReLoop vend ET fait réparer par des réparateurs partenaires (B2B) : on montre ceux qui traitent le secteur et la catégorie du produit
 *  et on ouvre une demande de réparation préremplie. Un visiteur voit l'offre, sans liste : l'annuaire est réservé aux clients connectés (ADR-044). */
import React from 'react';
import { View } from 'react-native';
import { router } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import { Badge, Button, Card, Text, t, useLang } from '@reloop/ui';
import { availabilityLabel, categoryLabel, spacing } from '@reloop/design-tokens';
import type { ShopProduct } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { useReferentials } from '../services/referentials';

export function RepairersBlock({ product }: { product: Pick<ShopProduct, 'name' | 'category' | 'sector' | 'compatibility'> }) {
  useLang();
  const api = useApi();
  const { status, signIn } = useAuth();
  const { sectorName } = useReferentials();
  const signedIn = status === 'signedIn';
  const q = useQuery({ queryKey: ['repairers-for', product.sector, product.category], enabled: signedIn, staleTime: 30_000,
    queryFn: () => api.repairers({ sector: product.sector ?? undefined, category: product.category ?? undefined, pageSize: 6 }) });
  const model = product.compatibility?.[0]?.equipmentModel;
  const ask = () => router.push({ pathname: '/repairs', params: { new: '1', ...(model ? { equipment_model: model } : {}), ...(product.category ? { category: product.category } : {}), ...(product.sector ? { sector: product.sector } : {}), symptom: '' } });
  const items = q.data?.items ?? [];
  const scope = [product.sector ? sectorName(product.sector) : null, product.category ? categoryLabel[product.category] ?? product.category : null].filter(Boolean).join(' · ');
  return (
    <Card testID="repairers-block" style={{ gap: spacing.sm }}>
      <Text variant="heading" accessibilityRole="header">Faire réparer ou entretenir</Text>
      <Text muted>ReLoop vend des pièces et fait aussi réparer vos équipements par des réparateurs partenaires, chacun dans son domaine{scope ? ` (${scope})` : ''}.</Text>
      {!signedIn ? (
        <View style={{ gap: spacing.sm }}>
          <Text variant="small" testID="repairers-guest">Connectez-vous pour voir les réparateurs partenaires disponibles et demander une réparation.</Text>
          <Button testID="repairers-signin" label="Se connecter" variant="secondary" onPress={() => void signIn()} />
        </View>
      ) : q.isLoading ? <Text variant="small" muted>Recherche des réparateurs disponibles…</Text> : q.isError ? (
        <Text variant="small" muted testID="repairers-unavailable">Les réparateurs partenaires ne sont pas consultables pour le moment ; votre demande reste possible.</Text>
      ) : (
        <View style={{ gap: spacing.xs }}>
          <Text variant="small" testID="repairers-count">{items.length === 0 ? 'Aucun réparateur partenaire disponible pour ce domaine pour le moment : vous pouvez tout de même déposer une demande.' : `${q.data?.total} réparateur(s) partenaire(s) disponible(s) pour ce domaine`}</Text>
          {items.slice(0, 3).map((r) => {
            const a = availabilityLabel[r.availability] ?? { label: r.availability, tone: 'neutral' as const };
            return (
              <View key={r.id} testID={`repairers-item-${r.id}`} style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
                <View style={{ flexShrink: 1 }}>
                  <Text style={{ fontWeight: '700' }}>{r.name}</Text>
                  <Text variant="caption" muted>{[r.city, r.specialties].filter(Boolean).join(' · ')}</Text>
                </View>
                <Badge label={a.label} tone={a.tone} />
              </View>
            );
          })}
        </View>
      )}
      {signedIn ? <Button testID="repairers-ask" label="Demander une réparation" onPress={ask} accessibilityLabel={t('Demander une réparation pour ce type d’équipement')} /> : null}
      <Text variant="caption" muted>Votre demande propose d'abord les pièces disponibles ; l'équipe ReLoop contacte ensuite un réparateur disponible et vous tient informé jusqu'à la fin de l'intervention.</Text>
    </Card>
  );
}
