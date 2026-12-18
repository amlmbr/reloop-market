/**
 * Tableau « Livraisons en direct » de la logistique : indicateurs (en route, à affecter, livreurs disponibles), chaque livreur en route avec sa distance restante et l'âge de sa dernière
 * position, et la carte de la livraison choisie. Lit les mêmes API que le suivi du client (`/v1/orders/{id}/tracking`) ; rafraîchi toutes les 5 s. Position « simulée » signalée.
 */
import React, { useState } from 'react';
import { View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { Badge, Button, Card, Text, TrackingMap, distanceKm, formatDateTime, t } from '@reloop/ui';
import { colors, spacing } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';

const ago = (iso?: string | null) => {
  if (!iso) return 'aucune position reçue';
  const s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  return s < 90 ? `il y a ${s} s` : `il y a ${Math.round(s / 60)} min`;
};

function Tile({ testID, label, value, tone }: { testID: string; label: string; value: string | number; tone?: string }) {
  return (
    <Card testID={testID} style={{ flexGrow: 1, flexBasis: 150, gap: 2, padding: spacing.md }}>
      <Text variant="caption" muted>{label}</Text>
      <Text variant="title" style={{ color: tone ?? colors.ink, fontVariant: ['tabular-nums'] }}>{value}</Text>
    </Card>
  );
}

export function LiveDeliveries({ counters, courierStats }: { counters: Record<string, number>; courierStats: { available: number; total: number; load: number; capacity: number } }) {
  const api = useApi();
  const [shown, setShown] = useState<number | null>(null);
  const live = useQuery({ queryKey: ['live-deliveries'], refetchInterval: 5000, queryFn: async () => {
    const page = await api.deliveries({ state: 'IN_DELIVERY', page: 1, pageSize: 8 });
    const rows = await Promise.all(page.items.map(async (d) => ({ d, tracking: await api.orderTracking(d.order_id).catch(() => null) })));
    return { total: page.total, rows };
  } });
  const rows = live.data?.rows ?? [];
  const current = rows.find((r) => r.d.id === shown) ?? rows[0];
  const pos = current?.tracking?.position;
  const dest = current?.tracking?.destination;
  return (
    <View testID="live-deliveries" style={{ gap: spacing.md }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
        <Tile testID="tile-in-delivery" label="En route maintenant" value={counters.IN_DELIVERY ?? 0} tone={colors.accentStrong} />
        <Tile testID="tile-to-assign" label="Prêtes, à affecter" value={counters.READY ?? 0} tone={(counters.READY ?? 0) > 0 ? '#B45309' : undefined} />
        <Tile testID="tile-delivered" label="Livrées" value={counters.DELIVERED ?? 0} />
        <Tile testID="tile-couriers" label="Livreurs disponibles" value={`${courierStats.available} / ${courierStats.total}`} />
        <Tile testID="tile-load" label="Charge des livreurs" value={courierStats.capacity ? `${Math.round((courierStats.load / courierStats.capacity) * 100)} %` : '—'} />
      </View>
      <Card testID="live-board" style={{ gap: spacing.sm }}>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: spacing.sm }}>
          <Text variant="heading" accessibilityRole="header">Livraisons en direct</Text>
          <Badge label={live.isError ? 'Suivi indisponible' : `${live.data?.total ?? 0} en route · actualisé toutes les 5 s`} tone={live.isError ? 'danger' : 'info'} />
        </View>
        {live.isLoading ? <Text variant="small" muted>Chargement du suivi…</Text>
          : rows.length === 0 ? <Text muted testID="live-empty">Aucune livraison en route pour le moment. Une livraison apparaît ici dès que le livreur a pris le colis.</Text> : (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg, alignItems: 'flex-start' }}>
            <View style={{ flexGrow: 1, flexBasis: 320, gap: spacing.xs }}>
              {rows.map(({ d, tracking }) => {
                const p = tracking?.position; const dst = tracking?.destination;
                const at = p?.recorded_at ?? undefined;
                const km = p && dst && p.latitude != null && p.longitude != null && dst.latitude != null && dst.longitude != null ? distanceKm({ latitude: p.latitude, longitude: p.longitude }, { latitude: dst.latitude, longitude: dst.longitude }) : null;
                return (
                  <View key={d.id} testID={`live-row-${d.id}`} style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap', borderBottomWidth: 1, borderBottomColor: colors.border, paddingBottom: spacing.xs }}>
                    <View style={{ flexShrink: 1 }}>
                      <Text style={{ fontWeight: '700' }}>{d.courier_name ?? 'Livreur'} → {d.city ?? 'destination'}</Text>
                      <Text variant="caption" muted>{d.ticket_number} · commande {d.order_id} · {p ? `${km !== null ? `${km.toFixed(1)} km restants · ` : ''}position ${ago(at)}${p.simulated ? ' (simulée)' : ''}` : 'en attente de la première position'}</Text>
                    </View>
                    <Button testID={`live-show-${d.id}`} label={current?.d.id === d.id ? 'Sur la carte' : 'Voir sur la carte'} variant={current?.d.id === d.id ? 'primary' : 'secondary'} onPress={() => setShown(d.id)} />
                  </View>
                );
              })}
            </View>
            <View style={{ flexGrow: 1, flexBasis: 320 }}>
              {dest && dest.latitude != null && dest.longitude != null ? <TrackingMap testID="live-map" destination={{ latitude: dest.latitude, longitude: dest.longitude }} courier={pos && pos.latitude != null && pos.longitude != null ? { latitude: pos.latitude, longitude: pos.longitude } : null} height={260} />
                : <Text muted>Destination inconnue.</Text>}
              {pos ? <Text variant="caption" muted testID="live-map-caption">{t('Dernière position')} : {formatDateTime(pos.recorded_at!)}</Text> : null}
            </View>
          </View>
        )}
      </Card>
    </View>
  );
}
