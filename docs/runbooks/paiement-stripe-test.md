# Paiement Stripe en mode test — mise en route et vérification

Le paiement est **simulé par défaut**. Pour payer par la page de Stripe (mode test, aucun argent réel) :

## 1. Créer les clés de test (par l'utilisateur, dans son compte Stripe)
1. Créer un compte Stripe et rester en **mode test** (interrupteur « Mode test » actif).
2. Developers -> API keys : copier la **clé secrète de test** `sk_test_…`.
3. (Facultatif, pour les webhooks) Developers -> Webhooks, ou `stripe listen --forward-to http://127.0.0.1:8003/v1/payments/webhooks/stripe` : copier le secret `whsec_…`.

## 2. Les mettre dans `.env` (jamais dans Git, jamais dans une conversation)
```
RELOOP_PAYMENT_PROVIDER=stripe
STRIPE_SECRET_KEY=sk_test_…
STRIPE_WEBHOOK_SECRET=whsec_…
```
Puis : `docker compose --profile core up -d --build payment-service` ; pour les applications : construire avec `EXPO_PUBLIC_PAYMENT_PROVIDER=stripe` (textes « Stripe · mode test »).

## 3. Cartes de test (publiées par Stripe)
| Carte | Résultat |
|---|---|
| 4242 4242 4242 4242 | paiement accepté |
| 4000 0000 0000 9995 | refusée : fonds insuffisants |
| 4000 0000 0000 0002 | refusée |
Date d'expiration future, CVC au choix.

## 4. Vérifier
- `python -m pytest tests/integration/services/test_stripe_flow.py` : s'adapte au faux serveur ; avec le vrai Stripe, la page de paiement est celle de Stripe (le remplissage automatique du faux formulaire ne s'applique pas : jouer le parcours à la main dans la boutique ou l'application).
- Parcours : panier -> « Confirmer la commande » -> page Stripe -> carte de test -> retour -> « Payée » + ticket de livraison ; « Annuler cette commande » -> remboursement visible dans le tableau de bord Stripe.

## Sans compte Stripe : faux serveur local
`scripts/stripe_stub.py` (conteneur `stripe-stub`, profil `stripe-stub`) imite la forme de l'API et la page de paiement ; **ce n'est pas Stripe** :
```
RELOOP_PAYMENT_PROVIDER=stripe STRIPE_SECRET_KEY=sk_test_stub STRIPE_API_BASE_URL=http://stripe-stub:8095 STRIPE_WEBHOOK_SECRET=whsec_stub \
  docker compose --profile core --profile stripe-stub up -d --build payment-service stripe-stub
```
Revenir au paiement simulé : relancer `docker compose --profile core up -d --build payment-service` sans ces variables.
