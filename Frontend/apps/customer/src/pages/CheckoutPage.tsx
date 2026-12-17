/** Route « /checkout » : récapitulatif, paiement simulé, commande avec clé d'idempotence rejouée si la réponse se perd. */
import { useQuery } from '@tanstack/react-query';
import React, { useRef, useState } from 'react';
import { ScrollView, View } from 'react-native';
import { router } from 'expo-router';
import * as Crypto from 'expo-crypto';
import { ApiError, NetworkError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, Notice, Screen, Text, formatMoney, useLang } from '@reloop/ui';
import { colors, spacing } from '@reloop/design-tokens';
import { useQueryClient } from '@tanstack/react-query';
import { useApi } from '../api/ApiProvider';
import { useAuth } from '@reloop/auth';
import { useCart } from '../contexte/CartProvider';
import { SignInGate } from '../components/Common';
import { useQuote } from '../services/queries';
import { openPaymentPage } from '../services/payment';
import { config } from '../api/config';

type Phase = { kind: 'idle' } | { kind: 'submitting' } | { kind: 'unknown'; message: string } | { kind: 'refused'; message: string; correlationId?: string };

/**
 * Commande : le prix et le stock sont REVÉRIFIÉS par le serveur, le total est calculé côté serveur (rien de tel n'est envoyé).
 * L'Idempotency-Key est créée UNE fois par tentative de commande et rejouée telle quelle si la réponse se perd : on ne
 * confirme jamais hors ligne, et un timeout n'est pas un refus (on propose de vérifier « Mes commandes »).
 */
export default function Checkout() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { status, user } = useAuth();
  const api = useApi();
  const { lines, estimatedTotalCents, clear } = useCart();
  const qc = useQueryClient();
  const key = useRef<string>(`web-${Crypto.randomUUID()}`);
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });
  const quote = useQuote(lines).data;
  // Un compte sans fiche client ne peut pas commander : on le dit avant, avec le chemin pour la créer.
  const profile = useQuery({ queryKey: ['my-profile'], enabled: status === 'signedIn', queryFn: () => api.myProfile() });
  const noRecord = profile.data === null;
  const totalCents = quote?.total_cents ?? estimatedTotalCents;

  if (status !== 'signedIn') return <Screen><SignInGate what="Connectez-vous pour passer commande." /></Screen>;
  if (lines.length === 0) return <Screen><EmptyState title="Votre panier est vide" action={<Button label="Parcourir le catalogue" onPress={() => router.dismissTo('/catalog')} />} /></Screen>;

  const submit = async () => {
    setPhase({ kind: 'submitting' });
    try {
      const order = await api.createOrder(lines.map((l) => ({ product_id: l.productId, quantity: l.quantity })), key.current);
      void qc.invalidateQueries({ queryKey: ['orders'] });
      for (const key of ['shop-products', 'shop-product', 'shop-products-by-ids', 'quote']) void qc.invalidateQueries({ queryKey: [key] });
      if (order.status !== 'PAYMENT_FAILED' && order.status !== 'CANCELLED') clear(); // en cas d'échec le panier est conservé pour réessayer
      else key.current = `web-${Crypto.randomUUID()}`; // nouvelle tentative = nouvelle demande métier
      if (order.status === 'PAYMENT_PENDING') {   // fournisseur réel (Stripe, mode test) : le client paie sur la page hébergée, puis revient
        try {
          if ((await openPaymentPage(api, order.id)) === 'returned') await api.checkOrderPayment(order.id).catch(() => undefined);
        } catch { /* la page de paiement est reproposée depuis le suivi de la commande */ }
        void qc.invalidateQueries({ queryKey: ['order', order.id] });
      }
      router.replace(`/order/${order.id}`);
    } catch (e) {
      if (e instanceof NetworkError) setPhase({ kind: 'unknown', message: describeError(e) });
      else setPhase({ kind: 'refused', message: describeError(e), correlationId: e instanceof ApiError ? e.correlationId : undefined });
    }
  };

  return (
    <ScrollView style={{ backgroundColor: colors.bg }}>
      <Screen testID="checkout">
        {noRecord ? (
          <Card testID="checkout-no-record" style={{ gap: spacing.sm }}>
            <Text>Complétez votre fiche client avant de commander.</Text>
            <Button testID="checkout-create-record" label="Créer ma fiche" onPress={() => router.navigate('/account')} />
          </Card>
        ) : null}
        <Card style={{ gap: spacing.sm }}>
          <Text variant="heading">Récapitulatif</Text>
          {lines.map((l) => (
            <View key={l.productId} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
              <Text style={{ flexShrink: 1 }}>{l.quantity} × {l.name}</Text>
              <Text>{formatMoney(quote?.lines.find((q) => q.product_id === l.productId)?.line_total_cents ?? l.quantity * l.priceCents)}</Text>
            </View>
          ))}
          {quote && quote.discount_cents > 0 ? (
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
              <Text variant="small" muted>dont remise « acheté avec »</Text>
              <Text variant="small" testID="checkout-discount">−{formatMoney(quote.discount_cents)}</Text>
            </View>
          ) : null}
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginTop: spacing.sm }}>
            <Text variant="heading">Total estimé</Text>
            <Text variant="heading" testID="checkout-total" style={{ color: colors.accentStrong }}>{formatMoney(totalCents)}</Text>
          </View>
          <Text variant="caption" muted>
            En confirmant, le stock est réservé 30 minutes le temps du paiement. Le paiement est SIMULÉ dans cet environnement de démonstration : aucune carte n'est demandée ni débitée. Avec un fournisseur réel (mode test), vous payez sur sa page sécurisée : jamais de carte saisie ici.
          </Text>
        </Card>

        {phase.kind === 'unknown' ? (
          <Notice testID="checkout-unknown" tone="warning">
            {`${phase.message} Nous ne savons pas si la commande a été enregistrée. Vous pouvez relancer la même demande sans risque de doublon, ou vérifier « Mes commandes ».`}
          </Notice>
        ) : null}
        {phase.kind === 'refused' ? (
          <Notice testID="checkout-refused" tone="danger">{`${phase.message}${phase.correlationId ? ` (référence ${phase.correlationId})` : ''}`}</Notice>
        ) : null}

        <Card style={{ gap: spacing.xs }}>
          <Text variant="heading">Coordonnées et livraison</Text>
          <Text>Compte : <Text style={{ fontWeight: '700' }}>{user?.username ?? 'connecté'}</Text></Text>
          <Text variant="small" muted>Cette démonstration ne gère ni adresse ni mode de livraison : le service de commandes n'en reçoit aucun, donc aucune adresse n'est demandée ni enregistrée.</Text>
        </Card>
        <Card style={{ gap: spacing.xs }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, flexWrap: 'wrap' }}><Text variant="heading">Paiement</Text><Badge label={config.paymentProvider === 'stripe' ? 'Stripe · mode test' : 'Simulé'} tone="info" /></View>
          <Text variant="small" muted>{config.paymentProvider === 'stripe' ? "Après confirmation, vous payez sur la page sécurisée de Stripe (mode test : cartes de test, aucun débit réel). Aucune carte n'est saisie dans ReLoop." : "Aucune carte n'est demandée. Le résultat du paiement est simulé par le service de paiement de démonstration."}</Text>
        </Card>
        <Button testID="confirm-order" disabled={noRecord} label={phase.kind === 'unknown' ? 'Relancer la même demande' : `Confirmer la commande · ${formatMoney(totalCents)}`} accessibilityLabel={phase.kind === 'unknown' ? 'Relancer la même demande' : `Confirmer la commande, total estimé ${formatMoney(totalCents)}`} loading={phase.kind === 'submitting'} onPress={() => void submit()} />
        {phase.kind === 'unknown' ? <Button testID="see-orders" label="Voir mes commandes" variant="secondary" onPress={() => router.dismissTo('/orders')} /> : null}
      </Screen>
    </ScrollView>
  );
}
