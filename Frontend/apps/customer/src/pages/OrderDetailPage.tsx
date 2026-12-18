/** Suivi d'une commande : statut réel, chronologie, articles, explication métier d'un échec. */
import React, { useState } from 'react';
import { ScrollView, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { ApiError, describeError } from '@reloop/api-client';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AccessibleDialog, Badge, Button, Card, TextField, EmptyState, ErrorState, LoadingList, Notice, OrderStatusBadge, OrderStatusTimeline, Screen, Text, TrackingMap, DeliveryInfo, formatDateTime, formatMoney, useLang } from '@reloop/ui';
import { colors, spacing, type StatusTone } from '@reloop/design-tokens';
import { SignInGate } from '../components/Common';
import { useAuth } from '@reloop/auth';
import { useOrder } from '../services/queries';
import { useApi } from '../api/ApiProvider';
import { BoughtTogether } from '../components/Recommendations';
import { openPaymentPage, paymentErrorMessage } from '../services/payment';
import { config } from '../api/config';

const TEST_MODE = config.paymentProvider === 'stripe';
const SIM = TEST_MODE ? '' : ' (simulation)';

const MESSAGES: Record<string, { tone: StatusTone; text: string }> = {
  PAID: { tone: 'success', text: TEST_MODE ? 'Paiement accepté (Stripe, mode test). Votre commande va être préparée.' : 'Paiement accepté (simulé). Votre commande va être préparée.' },
  PAYMENT_FAILED: { tone: 'danger', text: 'Le paiement a été refusé. Le stock réservé a été rendu : votre panier est conservé, vous pouvez réessayer.' },
  CANCELLED: { tone: 'danger', text: "La commande a été annulée (stock insuffisant). Aucun paiement n'a été effectué : votre panier est conservé." },
  PAYMENT_PENDING: { tone: 'warning', text: 'Nous vérifions le résultat du paiement. Cette page se met à jour automatiquement ; vous ne serez pas débité deux fois.' },
  PENDING: { tone: 'warning', text: "Votre commande est en cours de traitement. Cette page se met à jour automatiquement." },
  STOCK_RESERVED: { tone: 'info', text: 'Le stock est réservé, le paiement va démarrer.' },
  COMPENSATION_PENDING: { tone: 'warning', text: "Annulation en cours : le stock réservé est en train d'être rendu." },
  RETURNED: { tone: 'warning', text: "Le colis n'a pas pu vous être livré et est revenu à l'entrepôt. Le service client traite la suite : aucun remboursement n'est déclenché automatiquement." },
};

const EVENT_LABEL: Record<string, string> = {
  TICKET_ISSUED: 'Ticket de livraison émis', PREPARING: 'Commande en préparation', PICKED_UP: 'Colis pris en charge par le livreur', DELIVERED: 'Livré',
  READY: 'Colis prêt à partir', ASSIGNED: 'Un livreur est affecté à votre colis', IN_DELIVERY: 'Livraison en cours', FAILED_ATTEMPT: 'Tentative de livraison échouée',
  RETURN_STARTED: 'Retour du colis en cours', RETURNED: 'Colis revenu à l\'entrepôt',
  CANCEL_REQUESTED: 'Annulation demandée', CANCELLED: `Commande annulée, paiement remboursé${SIM}, pièces remises en stock`,
};
const INCIDENT: Record<string, string> = { CUSTOMER_ABSENT: 'destinataire absent', ADDRESS_ISSUE: "problème d'adresse", DAMAGED_PARCEL: 'colis abîmé', REFUSED: 'colis refusé', OTHER: 'autre incident' };
const REASONS: [string, string][] = [
  ['CHANGED_MIND', "J'ai changé d'avis"], ['ORDERED_BY_MISTAKE', "Commande passée par erreur"], ['WRONG_PRODUCT', 'Ce n\'est pas la bonne pièce'],
  ['FOUND_BETTER_PRICE', 'J\'ai trouvé moins cher ailleurs'], ['DELIVERY_TOO_LONG', 'Le délai de livraison est trop long'], ['OTHER', 'Autre motif'],
];
const reasonLabel = (code?: string | null) => REASONS.find(([c]) => c === code)?.[1] ?? code ?? '';

/** Annulation avec motif : la boîte s'ouvre seulement tant que le livreur n'a pas pris le colis (le serveur revérifie, 409 sinon). */
export function CancelDialog({ orderId, visible, onClose }: { orderId: number; visible: boolean; onClose: () => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const [code, setCode] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const missing = !code || (code === 'OTHER' && text.trim().length === 0);
  const submit = async () => {
    if (missing) return;
    setBusy(true);
    setProblem(null);
    try {
      await api.cancelOrder(orderId, code as never, text.trim() || undefined);
      void qc.invalidateQueries({ queryKey: ['order', orderId] });
      void qc.invalidateQueries({ queryKey: ['orders'] });
      for (const key of ['shop-products', 'shop-product', 'shop-products-by-ids', 'quote']) void qc.invalidateQueries({ queryKey: [key] });
      onClose();
    } catch (e) {
      setProblem(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <AccessibleDialog visible={visible} onClose={onClose} title="Annuler la commande" testID="cancel-dialog"
      footer={<Button testID="cancel-confirm" label="Confirmer l'annulation" variant="danger" loading={busy} disabled={missing} onPress={() => void submit()} />}>
      <Text muted>Choisissez le motif. Votre paiement sera remboursé (simulation) et les pièces remises en stock. Possible tant que le livreur n'a pas pris le colis.</Text>
      <View accessibilityRole="radiogroup" style={{ gap: spacing.xs }}>
        {REASONS.map(([c, label]) => <Button key={c} testID={`cancel-reason-${c}`} label={label} variant="secondary" selected={code === c} onPress={() => setCode(c)} />)}
      </View>
      <TextField label={code === 'OTHER' ? 'Précisez le motif (obligatoire)' : 'Précisions (facultatif)'} testID="cancel-reason-text" value={text} onChangeText={setText} maxLength={300} multiline />
      {problem ? <Notice testID="cancel-error" tone="danger">{problem}</Notice> : null}
    </AccessibleDialog>
  );
}

/** Commande en attente de paiement chez le fournisseur (Stripe, mode test) : ouvrir la page de paiement, puis relire le résultat. */
/** Carte : destination approximative, puis position du livreur tant qu'il a le colis (relue toutes les 5 s). */
function LiveTracking({ orderId, status }: { orderId: number; status: string }) {
  const api = useApi();
  const onTheWay = status === 'PICKED_UP' || status === 'IN_DELIVERY';
  const q = useQuery({ queryKey: ['tracking', orderId, status], queryFn: () => api.orderTracking(orderId), refetchInterval: onTheWay ? 5000 : false });
  if (q.isError) return <Notice tone="warning" testID="tracking-error">{describeError(q.error)}</Notice>;
  if (!q.data?.destination) return null;
  const position = q.data.position;
  return (
    <View testID="live-tracking" style={{ gap: spacing.sm }}>
      <Text variant="heading">Suivi en direct</Text>
      {!onTheWay ? <Text variant="small" muted testID="tracking-waiting">La position du livreur s'affichera dès qu'il aura pris votre colis.</Text>
        : !position ? <Text variant="small" muted testID="tracking-no-position">Le livreur a votre colis. Sa position n'est pas encore partagée.</Text>
          : <Text variant="small" testID="tracking-updated">Position reçue le {formatDateTime(position.recorded_at!)}</Text>}
      {position?.simulated ? <Badge testID="tracking-simulated" label="Position simulée (démonstration)" tone="warning" /> : null}
      <DeliveryInfo state={q.data.delivery_state} courierName={q.data.courier_name} destination={q.data.destination.latitude != null && q.data.destination.longitude != null ? { latitude: q.data.destination.latitude, longitude: q.data.destination.longitude } : null}
        courier={position?.latitude != null && position?.longitude != null ? { latitude: position.latitude, longitude: position.longitude } : null} />
      <TrackingMap destination={{ latitude: q.data.destination.latitude!, longitude: q.data.destination.longitude! }}
        courier={position ? { latitude: position.latitude!, longitude: position.longitude! } : null} />
      <Text variant="caption" muted>La destination est placée au centre de la ville, pas à votre adresse exacte.</Text>
    </View>
  );
}

function PayNow({ orderId }: { orderId: number }) {
  const api = useApi();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['order', orderId] }); void qc.invalidateQueries({ queryKey: ['orders'] }); };
  const pay = async () => {
    setBusy(true); setProblem(null);
    try {
      if ((await openPaymentPage(api, orderId)) === 'returned') await api.checkOrderPayment(orderId);
      refresh();
    } catch (e) { setProblem(paymentErrorMessage(e)); } finally { setBusy(false); }
  };
  const verify = async () => {
    setBusy(true); setProblem(null);
    try { await api.checkOrderPayment(orderId); refresh(); } catch (e) { setProblem(describeError(e)); } finally { setBusy(false); }
  };
  return (
    <Card testID="order-pay" style={{ gap: spacing.sm }}>
      <Text variant="heading">Paiement à effectuer</Text>
      <Text variant="small" muted>Vous payez sur la page sécurisée du fournisseur (mode test : carte de test 4242 4242 4242 4242). Aucune carte n'est saisie dans ReLoop. Le stock est réservé 30 minutes.</Text>
      {problem ? <Notice testID="order-pay-error" tone="danger">{problem}</Notice> : null}
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        <Button testID="order-pay-now" label="Payer maintenant" loading={busy} onPress={() => void pay()} />
        <Button testID="order-pay-check" label="J'ai payé : vérifier" variant="secondary" disabled={busy} onPress={() => void verify()} />
      </View>
    </Card>
  );
}

export default function OrderPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { id } = useLocalSearchParams<{ id: string }>();
  const { status } = useAuth();
  const q = useOrder(Number(id));
  const [cancelOpen, setCancelOpen] = useState(false);
  if (status !== 'signedIn') return <Screen><SignInGate what="Le suivi de commande est réservé au client connecté." /></Screen>;
  if (q.isLoading) return <Screen><LoadingList rows={2} /></Screen>;
  if (q.isError) {
    const notFound = q.error instanceof ApiError && q.error.status === 404;
    return <Screen>{notFound
      ? <EmptyState testID="order-missing" title="Commande introuvable" hint="Elle n'existe pas ou ne vous appartient pas." action={<Button label="Mes commandes" onPress={() => router.dismissTo('/orders')} />} />
      : <ErrorState testID="order-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />}</Screen>;
  }
  const o = q.data!;
  const shipment = o.shipment;
  const byCustomer = o.status === 'CANCELLED' && !!shipment?.cancel_reason_code;
  const msg = byCustomer
    ? { tone: 'info' as StatusTone, text: `Commande annulée avant la prise en charge par le livreur (motif : ${reasonLabel(shipment!.cancel_reason_code)}). Paiement remboursé (simulation), pièces remises en stock.` }
    : o.status === 'CANCELLING' ? { tone: 'warning' as StatusTone, text: 'Annulation en cours : votre paiement est en train d\'être remboursé (simulation) et les pièces remises en stock.' } : MESSAGES[o.status];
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
        {o.status === 'PAYMENT_PENDING' ? <PayNow orderId={o.id} /> : null}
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
        {shipment ? (
          <Card testID="order-shipment" style={{ gap: spacing.sm }}>
            <Text variant="heading">Livraison</Text>
            <Text testID="order-ticket">Ticket de livraison : <Text style={{ fontWeight: '700' }} selectable>{shipment.ticket_number}</Text></Text>
            <Text variant="small" muted>Transporteur : {shipment.carrier} (simulé : aucun colis réel)</Text>
            {['READY', 'ASSIGNED', 'PICKED_UP', 'IN_DELIVERY'].includes(shipment.status) ? <LiveTracking orderId={o.id} status={shipment.status} /> : null}
            <View testID="order-tracking" accessibilityRole="list" style={{ gap: spacing.xs }}>
              {shipment.events.map((e, i) => (
                <View key={i} role="listitem" style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
                  <Text style={{ flexShrink: 1 }}>{EVENT_LABEL[e.code] ?? e.code}{e.code === 'FAILED_ATTEMPT' && e.detail ? ` — ${INCIDENT[e.detail] ?? 'incident'}` : ''}{e.code === 'CANCEL_REQUESTED' || (e.code === 'CANCELLED' && shipment.cancel_reason_text) ? ` — ${e.code === 'CANCELLED' ? shipment.cancel_reason_text : reasonLabel(e.detail)}` : ''}</Text>
                  <Text variant="small" muted>{formatDateTime(e.at)}</Text>
                </View>
              ))}
            </View>
            {shipment.can_cancel ? (
              <View style={{ gap: spacing.xs }}>
                <Button testID="cancel-order" label="Annuler cette commande" variant="secondary" onPress={() => setCancelOpen(true)} />
                <Text variant="caption" muted>Possible tant que le livreur n'a pas pris le colis.</Text>
              </View>
            ) : ['PICKED_UP', 'IN_DELIVERY', 'DELIVERED', 'FAILED_ATTEMPT', 'RETURNING', 'RETURNED'].includes(shipment.status) ? (
              <Text variant="caption" muted testID="cancel-closed">Le livreur a pris le colis : l'annulation n'est plus possible.</Text>
            ) : null}
          </Card>
        ) : null}
        <CancelDialog orderId={o.id} visible={cancelOpen} onClose={() => setCancelOpen(false)} />
        <Card testID="order-history" style={{ gap: spacing.sm }}>
          <Text variant="heading">Suivi</Text>
          <OrderStatusTimeline entries={(o.history ?? []).map((h) => ({ status: h.to_status, at: h.changed_at }))} />
        </Card>
        {o.status === 'PAYMENT_FAILED' || (o.status === 'CANCELLED' && !byCustomer) ? <Button testID="back-to-cart" label="Retourner au panier" onPress={() => router.dismissTo('/cart')} /> : null}
        <Button testID="order-to-orders" label="Voir mes commandes" variant="secondary" onPress={() => router.dismissTo('/orders')} />
      </Screen>
    </ScrollView>
  );
}
