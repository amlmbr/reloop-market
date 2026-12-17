/** Route « /payment/return » : retour de la page de paiement du fournisseur ; relit le paiement côté serveur puis ouvre le suivi de la commande. */
import React, { useEffect, useRef, useState } from 'react';
import { View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { describeError } from '@reloop/api-client';
import { Button, ErrorState, Notice, Screen, Text, useLang } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import { useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import { useApi } from '../api/ApiProvider';
import { SignInGate } from '../components/Common';

export default function PaymentReturn() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { order, result } = useLocalSearchParams<{ order?: string; result?: string }>();
  const { status } = useAuth();
  const api = useApi();
  const qc = useQueryClient();
  const [problem, setProblem] = useState<string | null>(null);
  const done = useRef(false);
  const id = Number(order);

  useEffect(() => {
    if (status !== 'signedIn' || !Number.isFinite(id) || done.current) return;
    done.current = true;
    api.checkOrderPayment(id)
      .then(() => { void qc.invalidateQueries({ queryKey: ['order', id] }); void qc.invalidateQueries({ queryKey: ['orders'] }); router.replace(`/order/${id}`); })
      .catch((e) => setProblem(describeError(e)));
  }, [status, id, api, qc]);

  if (status === 'loading') return <Screen><Text>Retour du paiement…</Text></Screen>;
  if (status !== 'signedIn') return <Screen><SignInGate what="Connectez-vous pour terminer le paiement de votre commande." /></Screen>;
  if (!Number.isFinite(id)) return <Screen><ErrorState testID="payment-return-error" message="Adresse de retour invalide : aucune commande indiquée." onRetry={() => router.replace('/orders')} /></Screen>;
  return (
    <Screen testID="payment-return">
      <View style={{ gap: spacing.md }}>
        <Text variant="heading">{result === 'cancel' ? 'Paiement non terminé' : 'Vérification du paiement…'}</Text>
        {result === 'cancel' ? <Notice tone="warning">Vous êtes revenu sans payer. La commande reste en attente : vous pouvez payer depuis son suivi.</Notice> : <Text muted>Nous relisons le résultat auprès du fournisseur de paiement.</Text>}
        {problem ? <Notice testID="payment-return-problem" tone="danger">{problem}</Notice> : null}
        <Button label="Voir la commande" variant="secondary" onPress={() => router.replace(`/order/${id}`)} />
      </View>
    </Screen>
  );
}
