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
import { CancelDialog } from './OrderDetailPage';

/** Commandes annulables depuis la liste : payées ou en préparation, donc pas encore prises en charge par le livreur (le serveur revérifie et répond 409 sinon). */
const CANCELLABLE = ['PAID', 'PREPARING'];

export default function Orders() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { status } = useAuth();
  const [page, setPage] = useState(1);
  const [cancelId, setCancelId] = useState<number | null>(null);
  const q = useOrders(page);
  if (status !== 'signedIn') return <Screen><SignInGate what="Vos commandes sont visibles après connexion." /></Screen>;
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  return (
    <Screen testID="orders">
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
                {CANCELLABLE.includes(o.status) ? (
                  <View style={{ alignItems: 'flex-start', gap: spacing.xs }}>
                    <Button testID={`order-cancel-${o.id}`} label="Annuler la commande" variant="secondary" accessibilityLabel={t(`Annuler la commande ${o.id}`)} onPress={() => setCancelId(o.id)} />
                    <Text variant="caption" muted>Possible tant que le livreur n'a pas pris le colis : paiement remboursé et pièces remises en stock.</Text>
                  </View>
                ) : o.status === 'SHIPPED' ? <Text variant="caption" muted testID={`order-cancel-closed-${o.id}`}>Le livreur a pris le colis : l'annulation n'est plus possible.</Text> : null}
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
      {cancelId !== null ? <CancelDialog orderId={cancelId} visible onClose={() => setCancelId(null)} /> : null}
    </Screen>
  );
}
