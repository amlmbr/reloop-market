/**
 * Mon espace : tableau de bord PERSONNEL du client connecté. Tout vient des API déjà exposées au client (commandes, réparations, panier local) : aucune route nouvelle, aucun chiffre écrit
 * en dur, aucun indicateur interne de l'atelier. Les droits et le filtrage de propriété restent côté serveur (orders-service et repairs-service ne renvoient QUE les objets du jeton).
 * Chaque bloc distingue chargement, absence de données et indisponibilité : un bloc en erreur ne cache pas les autres et n'est jamais présenté comme « aucune commande ».
 */
import React from 'react';
import { ScrollView, View } from 'react-native';
import { router } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import { ApiError, describeError } from '@reloop/api-client';
import { Button, Card, EmptyState, ErrorState, LoadingList, OrderStatusBadge, RepairStatusBadge, Screen, Text, formatDateTime, formatMoney, useLang, t } from '@reloop/ui';
import { layout, spacing, typography } from '@reloop/design-tokens';
import { SignInGate } from '../components/Common';
import { useApi } from '../api/ApiProvider';
import { useCart } from '../contexte/CartProvider';
import { useOrders } from '../services/queries';
import { serif } from '../components/repairs/parts';
import { LiveDeliveryCard } from '../components/LiveDeliveryCard';
import { jade } from '../components/repairs/theme';

/** Commande « en cours » : ni livrée, ni annulée, ni en échec de paiement. */
const FINISHED = new Set(['DELIVERED', 'CANCELLED', 'PAYMENT_FAILED', 'COMPENSATED']);
/** Étape de livraison lisible, d'après le statut réel de la commande. */
const DELIVERY_STAGE: Record<string, string> = { PAID: 'Payée, en attente de préparation', PREPARING: 'En préparation', SHIPPED: 'Colis pris en charge par le livreur', DELIVERED: 'Livrée' };
/** Demande de réparation qui attend une action du client : des propositions sont prêtes à être examinées. */
const REPAIR_NEEDS_ACTION = new Set(['MATCHED', 'PARTIALLY_MATCHED']);

function Block({ title, testID, children, action }: { title: string; testID: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <View testID={testID} style={{ gap: spacing.md }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
        <Text accessibilityRole="header" style={{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xl }}>{title}</Text>
        {action}
      </View>
      {children}
    </View>
  );
}

export default function Dashboard() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { status, user } = useAuth();
  const api = useApi();
  const cart = useCart();
  const enabled = status === 'signedIn';
  const orders = useOrders(1);
  const repairs = useQuery({ queryKey: ['repairs', 'dashboard'], enabled, refetchInterval: 30_000, queryFn: () => api.repairs({ pageSize: 5 }) });
  if (status !== 'signedIn') return <Screen><SignInGate what="Votre espace personnel est réservé au client connecté." /></Screen>;

  const items = orders.data?.items ?? [];
  const inProgress = items.filter((o) => !FINISHED.has(o.status));
  const latest = items.slice(0, 3);
  const deliveries = items.filter((o) => o.ticket_number && ['PAID', 'PREPARING', 'SHIPPED', 'DELIVERED'].includes(o.status)).slice(0, 4);
  const toPay = items.filter((o) => o.status === 'PAYMENT_PENDING');
  const repairRows = repairs.data?.items ?? [];
  const repairsToReview = repairRows.filter((r) => REPAIR_NEEDS_ACTION.has(r.status));

  // « À faire » : uniquement des constats tirés des données réelles ; rien n'est inventé, et une source indisponible est signalée plutôt que comptée pour zéro.
  const todo: { key: string; text: string; label: string; go: () => void }[] = [];
  toPay.forEach((o) => todo.push({ key: `pay-${o.id}`, text: `La commande n° ${o.id} attend la confirmation de son paiement.`, label: 'Ouvrir la commande', go: () => router.push(`/order/${o.id}`) }));
  repairsToReview.forEach((r) => todo.push({ key: `rep-${r.id}`, text: `Des propositions de pièces sont prêtes pour « ${r.equipment_model} ».`, label: 'Examiner les propositions', go: () => router.push({ pathname: '/repairs/[id]', params: { id: r.id } }) }));
  if (cart.count > 0) todo.push({ key: 'cart', text: `Votre panier contient ${cart.count} article${cart.count > 1 ? 's' : ''}.`, label: 'Voir le panier', go: () => router.navigate('/cart') });
  const todoUnknown = orders.isError || repairs.isError;

  return (
    <ScrollView style={{ backgroundColor: jade.ivory }} contentContainerStyle={{ flexGrow: 1 }}>
      <View testID="dashboard" style={{ width: '100%', maxWidth: layout.contentMaxWidth, alignSelf: 'center', padding: spacing.lg, gap: spacing.xl }}>
        <View style={{ gap: spacing.xs }}>
          <Text accessibilityRole="header" style={{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xxl }}>Mon espace</Text>
          <Text variant="small" muted testID="dashboard-user">Connecté : {user?.username ?? 'compte client'}. Vous ne voyez ici que vos propres commandes, livraisons et demandes.</Text>
        </View>

        <LiveDeliveryCard />

        <Block title="À faire" testID="dashboard-todo">
          {orders.isLoading || repairs.isLoading ? <LoadingList rows={2} testID="dashboard-todo-loading" /> : (
            <View style={{ gap: spacing.sm }}>
              {todo.length === 0 && !todoUnknown ? <EmptyState testID="dashboard-todo-empty" title="Rien à faire pour le moment" hint="Vos paiements, propositions de pièces et paniers en attente apparaîtront ici." /> : null}
              {todo.map((t) => (
                <Card key={t.key} testID={`todo-${t.key}`} style={{ gap: spacing.sm }}>
                  <Text>{t.text}</Text>
                  <Button label={t.label} variant="secondary" onPress={t.go} />
                </Card>
              ))}
              {todoUnknown ? <Text variant="small" muted testID="dashboard-todo-partial">Certaines actions ne peuvent pas être vérifiées : une de vos listes est indisponible (voir ci-dessous).</Text> : null}
            </View>
          )}
        </Block>

        <Block title="Commandes en cours" testID="dashboard-orders-progress" action={<Button testID="dashboard-all-orders" label="Toutes mes commandes" variant="secondary" onPress={() => router.navigate('/orders')} />}>
          {orders.isLoading ? <LoadingList rows={2} testID="dashboard-orders-loading" /> : orders.isError ? (
            <ErrorState testID="dashboard-orders-error" message={describeError(orders.error)} correlationId={orders.error instanceof ApiError ? orders.error.correlationId : undefined} onRetry={() => void orders.refetch()} />
          ) : inProgress.length === 0 ? <EmptyState testID="dashboard-orders-progress-empty" title="Aucune commande en cours" hint="Les commandes payées et pas encore livrées apparaissent ici." /> : (
            <View style={{ gap: spacing.sm }}>
              {inProgress.slice(0, 4).map((o) => (
                <Card key={o.id} testID={`dashboard-order-${o.id}`} accessibilityLabel={t(`Commande ${o.id}`)} onPress={() => router.push(`/order/${o.id}`)} style={{ gap: spacing.xs }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
                    <Text variant="heading">Commande n° {o.id}</Text><OrderStatusBadge status={o.status} />
                  </View>
                  <Text variant="small" muted>{formatDateTime(o.created_at)} · {formatMoney(o.total_cents, o.currency)}</Text>
                </Card>
              ))}
            </View>
          )}
        </Block>

        <Block title="Livraisons et suivi" testID="dashboard-deliveries">
          {orders.isLoading ? <LoadingList rows={1} testID="dashboard-deliveries-loading" /> : orders.isError ? (
            <Text variant="small" muted testID="dashboard-deliveries-unavailable">Le suivi des livraisons est indisponible tant que la liste de vos commandes ne se charge pas.</Text>
          ) : deliveries.length === 0 ? <EmptyState testID="dashboard-deliveries-empty" title="Aucune livraison à suivre" hint="Un ticket de livraison est émis dès que le paiement d'une commande est confirmé." /> : (
            <View style={{ gap: spacing.sm }}>
              {deliveries.map((o) => (
                <Card key={o.id} testID={`dashboard-delivery-${o.id}`} accessibilityLabel={t(`Livraison de la commande ${o.id}`)} onPress={() => router.push(`/order/${o.id}`)} style={{ gap: spacing.xs }}>
                  <Text variant="heading">Ticket {o.ticket_number}</Text>
                  <Text variant="small">Commande n° {o.id} — {DELIVERY_STAGE[o.status] ?? o.status}</Text>
                </Card>
              ))}
            </View>
          )}
        </Block>

        <Block title="Dernières commandes" testID="dashboard-orders-latest">
          {orders.isLoading ? <LoadingList rows={2} /> : orders.isError ? <Text variant="small" muted testID="dashboard-latest-unavailable">Indisponible : voir l'erreur de « Commandes en cours ».</Text>
            : latest.length === 0 ? <EmptyState testID="dashboard-latest-empty" title="Aucune commande pour le moment" hint="Vos commandes apparaîtront ici dès la première validation." action={<Button label="Parcourir le catalogue" onPress={() => router.navigate('/catalog')} />} /> : (
              <View style={{ gap: spacing.sm }}>
                {latest.map((o) => (
                  <Card key={o.id} testID={`dashboard-latest-${o.id}`} onPress={() => router.push(`/order/${o.id}`)} style={{ gap: spacing.xs }}>
                    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
                      <Text variant="heading">Commande n° {o.id}</Text><Text>{formatMoney(o.total_cents, o.currency)}</Text>
                    </View>
                    <Text variant="small" muted>{formatDateTime(o.created_at)}</Text>
                  </Card>
                ))}
              </View>
            )}
        </Block>

        <Block title="Mes demandes de réparation" testID="dashboard-repairs" action={<Button testID="dashboard-all-repairs" label="Toutes mes demandes" variant="secondary" onPress={() => router.navigate('/repairs')} />}>
          {repairs.isLoading ? <LoadingList rows={2} testID="dashboard-repairs-loading" /> : repairs.isError ? (
            <ErrorState testID="dashboard-repairs-error" message={describeError(repairs.error)} correlationId={repairs.error instanceof ApiError ? repairs.error.correlationId : undefined} onRetry={() => void repairs.refetch()} />
          ) : repairRows.length === 0 ? <EmptyState testID="dashboard-repairs-empty" title="Aucune demande" hint="Vos demandes de réparation apparaîtront ici." action={<Button label="Faire une demande" onPress={() => router.navigate('/repairs')} />} /> : (
            <View style={{ gap: spacing.sm }}>
              {repairRows.map((r) => (
                <Card key={r.id} testID={`dashboard-repair-${r.id}`} accessibilityLabel={t(`Demande ${r.equipment_model}`)} onPress={() => router.push({ pathname: '/repairs/[id]', params: { id: r.id } })} style={{ gap: spacing.xs }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                    <Text variant="heading" style={{ flexShrink: 1 }}>{r.equipment_model}</Text><RepairStatusBadge status={r.status} />
                  </View>
                  <Text variant="caption" muted>Créée le {formatDateTime(r.created_at)}</Text>
                </Card>
              ))}
            </View>
          )}
        </Block>

        <Block title="Accès rapide" testID="dashboard-quick">
          <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
            <Button testID="quick-catalog" label="Catalogue" variant="secondary" onPress={() => router.navigate('/catalog')} />
            <Button testID="quick-cart" label={cart.count > 0 ? `Panier (${cart.count})` : 'Panier'} variant="secondary" onPress={() => router.navigate('/cart')} />
            <Button testID="quick-favorites" label="Favoris" variant="secondary" onPress={() => router.navigate('/favorites')} />
            <Button testID="quick-repairs" label="Nouvelle réparation" variant="secondary" onPress={() => router.navigate('/repairs')} />
            <Button testID="quick-help" label="Aide" variant="secondary" onPress={() => router.navigate('/help')} />
            <Button testID="quick-account" label="Mon profil" variant="secondary" onPress={() => router.navigate('/account')} />
          </View>
        </Block>
      </View>
    </ScrollView>
  );
}
