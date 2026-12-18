/**
 * « Ma livraison en direct » : en tête de Mes commandes et de Mon espace. Si une commande est en route, carte avec votre destination (centre de la ville, pas votre adresse exacte) et la position
 * du livreur qui se déplace (relue toutes les 5 s), distance restante et ancienneté de la dernière position ; sinon, explique où apparaîtra le suivi. Position « simulée » signalée.
 */
import React from 'react';
import { View } from 'react-native';
import { router } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import { Badge, Button, Card, DeliveryInfo, Text, TrackingMap, distanceKm, formatDateTime, useLang } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';

export function LiveDeliveryCard() {
  useLang();
  const api = useApi();
  const { status } = useAuth();
  const enabled = status === 'signedIn';
  const q = useQuery({ queryKey: ['live-delivery-card'], enabled, refetchInterval: 5000, queryFn: async () => {
    const page = await api.orders({ status: 'SHIPPED', page: 1, pageSize: 1 });
    const order = page.items[0];
    if (!order) return null;
    return { order, tracking: await api.orderTracking(order.id).catch(() => null) };
  } });
  if (!enabled || q.isLoading) return null;
  const data = q.data;
  if (!data) {
    return (
      <Card testID="live-delivery-empty" style={{ gap: spacing.xs }}>
        <Text variant="heading" accessibilityRole="header">Ma livraison en direct</Text>
        <Text variant="small" muted>Aucune livraison en route pour le moment. Dès que le livreur prend votre colis, la carte s'affiche ici : votre position, celle du livreur et son déplacement en temps réel.</Text>
      </Card>
    );
  }
  const { order, tracking } = data;
  const pos = tracking?.position;
  const dest = tracking?.destination;
  const ok = dest?.latitude != null && dest?.longitude != null;
  const km = ok && pos?.latitude != null && pos?.longitude != null ? distanceKm({ latitude: pos.latitude, longitude: pos.longitude }, { latitude: dest!.latitude!, longitude: dest!.longitude! }) : null;
  return (
    <Card testID="live-delivery-card" style={{ gap: spacing.sm }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
        <Text variant="heading" accessibilityRole="header">Ma livraison en direct · commande n° {order.id}</Text>
        {pos?.simulated ? <Badge testID="live-delivery-simulated" label="Position simulée (démonstration)" tone="warning" /> : <Badge label="En route" tone="info" />}
      </View>
      <Text variant="small" testID="live-delivery-text">
        {tracking?.courier_name ? `${tracking.courier_name} apporte votre colis` : 'Votre colis est en route'}
        {km !== null ? ` · ${km.toFixed(1)} km restants` : ''}{pos?.recorded_at ? ` · position reçue le ${formatDateTime(pos.recorded_at)}` : ' · position pas encore partagée'}
      </Text>
      {ok ? <TrackingMap testID="live-delivery-map" height={240} destination={{ latitude: dest!.latitude!, longitude: dest!.longitude! }}
        courier={pos?.latitude != null && pos?.longitude != null ? { latitude: pos.latitude, longitude: pos.longitude } : null} /> : null}
      <DeliveryInfo state={tracking?.delivery_state} courierName={tracking?.courier_name} destination={ok ? { latitude: dest!.latitude!, longitude: dest!.longitude! } : null}
        courier={pos?.latitude != null && pos?.longitude != null ? { latitude: pos.latitude, longitude: pos.longitude } : null} />
      <Button testID="live-delivery-open" label="Ouvrir le suivi de la commande" variant="secondary" onPress={() => router.push(`/order/${order.id}`)} />
    </Card>
  );
}
