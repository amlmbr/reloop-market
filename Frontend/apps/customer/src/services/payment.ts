/**
 * Paiement par page hébergée (Stripe, mode test) : la carte se saisit chez le fournisseur, jamais dans ReLoop. Même principe sur toutes les plateformes :
 * web = redirection de la page (retour sur /payment/return) ; Android et iOS = navigateur système avec retour par lien profond (reloopcustomer://payment/return),
 * puis relecture du paiement par le serveur (payment-check). Aucun montant, aucune carte, aucun secret ne passe par ce code.
 */
import { Platform } from 'react-native';
import * as WebBrowser from 'expo-web-browser';
import { ApiError, NetworkError, describeError, type ApiClient } from '@reloop/api-client';

declare const window: { location: { assign: (url: string) => void } };

/** Message lisible pour une erreur de paiement : un échec du navigateur système (module natif) garde son texte au lieu de « erreur inattendue ». */
export function paymentErrorMessage(e: unknown): string {
  if (e instanceof ApiError || e instanceof NetworkError) return describeError(e);
  return e instanceof Error && e.message ? `Ouverture de la page de paiement impossible : ${e.message}` : describeError(e);
}

export const NATIVE_RETURN_URL = 'reloopcustomer://payment/return';

/** Résultat de l'ouverture : `redirected` = la page web est quittée (le retour se fait sur /payment/return) ; `returned` = l'utilisateur est revenu dans l'application. */
export async function openPaymentPage(api: ApiClient, orderId: number): Promise<'redirected' | 'returned'> {
  const session = await api.createPaymentSession(orderId, Platform.OS === 'web' ? 'web' : 'native');
  if (Platform.OS === 'web') {
    window.location.assign(session.checkout_url);
    return 'redirected';
  }
  await WebBrowser.openAuthSessionAsync(session.checkout_url, NATIVE_RETURN_URL);
  return 'returned';
}
