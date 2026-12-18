/** Mes commandes : liste paginée du client connecté. */
import React, { useState } from 'react';
import { FlatList, View } from 'react-native';
import { router } from 'expo-router';
import { ApiError, describeError } from '@reloop/api-client';
import { Button, Card, EmptyState, ErrorState, LoadingList, OrderStatusBadge, Screen, Text, formatDateTime, formatMoney, useLang, t } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import { SignInGate } from '../components/Common';
import { useAuth } from '@reloop/auth';
import { useOrders } from '../services/queries';
import { LiveDeliveryCard } from '../components/LiveDeliveryCard';

export default function Orders() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { status } = useAuth();
  const [page, setPage] = useState(1);
  const q = useOrders(page);
  if (status !== 'signedIn') return <Screen><SignInGate what="Vos commandes sont visibles après connexion." /></Screen>;
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  return (
    <Screen testID="orders">
      <LiveDeliveryCard />
      {q.isLoading ? <LoadingList testID="orders-loading" /> : q.isError ? (
        <ErrorState testID="orders-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
      ) : q.data && q.data.items.length === 0 ? (
        <EmptyState testID="orders-empty" title="Aucune commande pour le moment" hint="Vos commandes apparaîtront ici dès la première validation." action={<Button label="Parcourir le catalogue" onPress={() => router.dismissTo('/catalog')} />} />
      ) : (
        <>
          <FlatList
            data={q.data?.items ?? []}
            keyExtractor={(o) => String(o.id)}
            contentContainerStyle={{ gap: spacing.md }}
            renderItem={({ item: o }) => (
              <Card testID={`order-${o.id}`} accessibilityLabel={t(`Commande ${o.id}`)} onPress={() => router.push(`/order/${o.id}`)} style={{ gap: spacing.xs }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
                  <Text variant="heading">Commande n° {o.id}</Text>
                  <OrderStatusBadge status={o.status} />
                </View>
                <Text variant="small" muted>{formatDateTime(o.created_at)}</Text>
                {o.ticket_number ? <Text variant="small" testID={`order-ticket-${o.id}`}>Ticket de livraison : {o.ticket_number}</Text> : null}
                <Text variant="heading">{formatMoney(o.total_cents, o.currency)}</Text>
              </Card>
            )}
          />
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
            <Button testID="orders-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((p) => p - 1)} />
            <Text variant="small" muted>Page {page} / {pages}</Text>
            <Button testID="orders-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((p) => p + 1)} />
          </View>
        </>
      )}
    </Screen>
  );
}
