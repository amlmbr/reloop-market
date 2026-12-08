/** Suivi d'une commande : statut réel, chronologie, articles, explication métier d'un échec. */
import React from 'react';
import { ScrollView, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, OrderStatusBadge, OrderStatusTimeline, Screen, Text, formatDateTime, formatMoney } from '@reloop/ui';
import { colors, spacing, type StatusTone } from '@reloop/design-tokens';
import { SignInGate } from '../../src/components';
import { useAuth } from '@reloop/auth';
import { useOrder } from '../../src/queries';
import { BoughtTogether } from '../../src/recommendations';

const MESSAGES: Record<string, { tone: StatusTone; text: string }> = {
  PAID: { tone: 'success', text: 'Paiement accepté (simulé). Votre commande va être préparée.' },
  PAYMENT_FAILED: { tone: 'danger', text: 'Le paiement a été refusé. Le stock réservé a été rendu : votre panier est conservé, vous pouvez réessayer.' },
  CANCELLED: { tone: 'danger', text: "La commande a été annulée (stock insuffisant). Aucun paiement n'a été effectué : votre panier est conservé." },
  PAYMENT_PENDING: { tone: 'warning', text: 'Nous vérifions le résultat du paiement. Cette page se met à jour automatiquement ; vous ne serez pas débité deux fois.' },
  PENDING: { tone: 'warning', text: "Votre commande est en cours de traitement. Cette page se met à jour automatiquement." },
  STOCK_RESERVED: { tone: 'info', text: 'Le stock est réservé, le paiement va démarrer.' },
  COMPENSATION_PENDING: { tone: 'warning', text: "Annulation en cours : le stock réservé est en train d'être rendu." },
};

export default function OrderPage() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { status } = useAuth();
  const q = useOrder(Number(id));
  if (status !== 'signedIn') return <Screen><SignInGate what="Le suivi de commande est réservé au client connecté." /></Screen>;
  if (q.isLoading) return <Screen><LoadingList rows={2} /></Screen>;
  if (q.isError) {
    const notFound = q.error instanceof ApiError && q.error.status === 404;
    return <Screen>{notFound
      ? <EmptyState testID="order-missing" title="Commande introuvable" hint="Elle n'existe pas ou ne vous appartient pas." action={<Button label="Mes commandes" onPress={() => router.dismissTo('/orders')} />} />
      : <ErrorState testID="order-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />}</Screen>;
  }
  const o = q.data!;
  const msg = MESSAGES[o.status];
  const bought = ['PAID', 'PREPARING', 'SHIPPED', 'DELIVERED'].includes(o.status);
  return (
    <ScrollView style={{ backgroundColor: colors.bg }}>
      <Screen testID="order">
        <Card style={{ gap: spacing.sm }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: spacing.md }}>
            <Text variant="title" testID="order-title">Commande n° {o.id}</Text>
            <OrderStatusBadge status={o.status} />
          </View>
          <Text muted>Passée le {formatDateTime(o.created_at)}</Text>
          <Text variant="display" style={{ color: colors.accentStrong }} testID="order-total">{formatMoney(o.total_cents, o.currency)}</Text>
          <Text variant="caption" muted>Total calculé par le serveur à partir des prix en vigueur à la commande.</Text>
        </Card>
        {msg ? <Notice testID="order-message" tone={msg.tone}>{msg.text}</Notice> : null}
        <Card style={{ gap: spacing.sm }}>
          <Text variant="heading">Articles</Text>
          {o.items?.map((i) => (
            <View key={i.product_id} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
              <View style={{ flexShrink: 1, gap: spacing.xs }}>
                <Text>{i.quantity} × {i.name} <Text variant="caption" muted>({i.sku})</Text></Text>
                {i.discount_percent > 0 ? <Badge testID={`order-discount-${i.product_id}`} label={`Remise −${i.discount_percent} %`} tone="success" /> : null}
              </View>
              <View style={{ alignItems: 'flex-end' }}>
                {i.discount_percent > 0 ? <Text variant="small" muted style={{ textDecorationLine: 'line-through' }}>{formatMoney(i.list_unit_price_cents * i.quantity)}</Text> : null}
                <Text>{formatMoney(i.line_total_cents)}</Text>
              </View>
            </View>
          ))}
        </Card>
        {bought && o.items?.length ? (
          <BoughtTogether afterPurchase productIds={o.items.map((i) => i.product_id)} names={Object.fromEntries(o.items.map((i) => [i.product_id, i.name]))} />
        ) : null}
        <Card testID="order-history" style={{ gap: spacing.sm }}>
          <Text variant="heading">Suivi</Text>
          <OrderStatusTimeline entries={(o.history ?? []).map((h) => ({ status: h.to_status, at: h.changed_at }))} />
        </Card>
        {o.status === 'PAYMENT_FAILED' || o.status === 'CANCELLED' ? <Button testID="back-to-cart" label="Retourner au panier" onPress={() => router.dismissTo('/cart')} /> : null}
        <Button testID="order-to-orders" label="Voir mes commandes" variant="secondary" onPress={() => router.dismissTo('/orders')} />
      </Screen>
    </ScrollView>
  );
}
