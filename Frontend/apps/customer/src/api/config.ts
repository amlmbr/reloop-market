/** Configuration PUBLIQUE (variables EXPO_PUBLIC_*). Aucun secret : un client public OIDC n'a pas de secret (PKCE). */
import { Platform } from 'react-native';

export const config = {
  apiUrl: process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:18081',
  issuer: process.env.EXPO_PUBLIC_OIDC_ISSUER ?? 'http://localhost:18080/realms/reloop',
  clientIdWeb: process.env.EXPO_PUBLIC_OIDC_CLIENT_WEB ?? 'reloop-customer-web',
  clientIdMobile: process.env.EXPO_PUBLIC_OIDC_CLIENT_MOBILE ?? 'reloop-customer-mobile',
  scheme: 'reloopcustomer',
  /** Fournisseur de paiement de l'environnement (reflet de RELOOP_PAYMENT_PROVIDER) : décide des textes ; le serveur reste la seule vérité. 'simulated' (défaut) ou 'stripe'. */
  paymentProvider: (process.env.EXPO_PUBLIC_PAYMENT_PROVIDER ?? 'simulated') as 'simulated' | 'stripe',
  /** Adresse de contact affichée en pied de page ; vide = « Aucun contact n'est configuré » (aucune coordonnée inventée). */
  contactEmail: process.env.EXPO_PUBLIC_CONTACT_EMAIL ?? '',
  /** Adresse des médias (photographies, film) lus par les applications NATIVES ; le web les sert lui-même. Publique, sans secret. */
  mediaUrl: Platform.OS === 'web' ? '' : (process.env.EXPO_PUBLIC_MEDIA_URL ?? 'http://localhost:8081').replace(/\/$/, ''),
};
