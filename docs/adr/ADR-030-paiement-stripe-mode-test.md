# ADR-030 — Paiement par page hébergée (Stripe, mode test) à côté du paiement simulé

Statut : acceptée, 2026-12-09. Le circuit est **vérifié contre un faux serveur Stripe local** ; il n'est **pas encore vérifié contre le vrai Stripe** (les clés de test du compte de l'utilisateur sont nécessaires).

## Besoin
Le paiement était entièrement simulé (service `payment-service` qui décide du résultat). Demande : un système « proche du réel », valable sur le web, Android et iOS, sans jamais manipuler un vrai argent ni une vraie carte.

## Décision
- **Stripe Checkout (page hébergée), mode test.** Le client saisit sa carte sur la page de Stripe ; ReLoop ne reçoit, ne transmet et ne stocke aucune donnée de carte (périmètre de conformité minimal). Seuls circulent des identifiants (`cs_test_…`, `pi_test_…`, `re_test_…`).
- **Deux fournisseurs derrière le même contrat.** `RELOOP_PAYMENT_PROVIDER=simulated` (défaut, inchangé : tous les tests existants restent valables) ou `stripe`. Aucun changement d'API pour l'appelant : un paiement Stripe commence en `PENDING`.
- **La saga reste la même.** Un paiement `PENDING` est traité comme un résultat « non connu » (`PAYMENT_UNKNOWN`, déjà prévu pour les timeouts) : la commande reste `PAYMENT_PENDING` (« Paiement en cours de vérification »), le stock reste réservé (30 min), et la réconciliation relit le paiement jusqu'au résultat. Session Stripe créée avec une échéance de 30 minutes ; expirée -> `DECLINED` (`CHECKOUT_EXPIRED`) -> compensation habituelle.
- **Création de la page à la demande** : `POST /v1/orders/{id}/payment-session` (propriétaire ou personnel, sinon 404) -> `POST /v1/payments/{id}/checkout-session` côté service de paiement. Idempotent : une session encore valable est renvoyée telle quelle, une session expirée est remplacée. L'adresse de retour dépend de la plateforme (`web` : `/payment/return` ; `native` : lien profond `reloopcustomer://payment/return`).
- **Retour du client** : `POST /v1/orders/{id}/payment-check` relit le paiement chez Stripe et fait avancer la saga tout de suite (sans cela, la reprise planifiée la ferait en ≤ 60 s). Idempotent.
- **Webhooks** (`POST /v1/payments/webhooks/stripe`) : route publique **sans jeton** (`PublicRoute` dans `reloop-common`), authentifiée par la **signature** `Stripe-Signature` (HMAC-SHA256 sur le corps brut, tolérance 5 min, comparaison à temps constant). L'événement n'est qu'un déclencheur : l'état est relu chez Stripe (idempotent, rejouable). Non exposée par la gateway ; en local, `stripe listen --forward-to http://127.0.0.1:8003/v1/payments/webhooks/stripe`.
- **Remboursement réel (test)** : l'annulation avant la prise en charge du colis appelle `POST /v1/refunds` de Stripe (clé d'idempotence `refund-<id>`).
- **Secrets** : `STRIPE_SECRET_KEY` (sk_test_…) et `STRIPE_WEBHOOK_SECRET` (whsec_…) viennent de `.env` (jamais versionné, jamais journalisés ni renvoyés). La clé publiable n'est pas nécessaire (la carte ne se saisit pas dans l'application).

## Ce qui est vérifié (preuves)
- JUnit : signature des webhooks (6 cas : valide, corps modifié, mauvais secret, rejeu, en-têtes absents, plusieurs signatures) ; client Stripe contre un faux serveur local (5 cas : session, lecture, remboursement, erreur traduite sans fuite de la clé, absence de clé).
- Intégration sur la pile réelle avec le faux serveur `scripts/stripe_stub.py` (qui n'est PAS Stripe) : `tests/integration/services/test_stripe_flow.py`, 10 tests (commande en attente, page de paiement, carte refusée puis acceptée, rejeu et simultanéité des sessions, relecture à répétition, remboursement par le fournisseur, autre client refusé, webhook signé/mal signé/rejoué).
- Navigateur (web) : `customer-stripe.spec.ts`, 2 tests (redirection, carte refusée, carte de test, retour, commande payée ; retour sans payer puis « Payer maintenant »).
- Android (application compilée, émulateur) : commande n° 113 -> page de paiement dans Chrome -> carte de test -> retour par lien profond -> « Payée », ticket de livraison.

## Limites
- **Pas de vérification contre le vrai Stripe** : les clés de test du compte de l'utilisateur sont nécessaires (voir `docs/runbooks/paiement-stripe-test.md`). Le faux serveur imite la forme de l'API (sessions, remboursements, cartes de test connues), pas ses comportements (3-D Secure, SCA, litiges).
- Pas de pourboire, d'abonnement, de TVA ni de devise autre que l'euro. Pas de paiement partiel ni de remboursement partiel.
- Le webhook n'est pas joignable sans tunnel ; la relecture au retour du client et la réconciliation de la saga couvrent le cas.
- iOS : même code (navigateur système et lien profond), non exécuté (Windows).

## Alternatives écartées
- SDK natif Stripe (`@stripe/stripe-react-native`) : formulaire de carte dans l'application, module natif de plus, web non équivalent : ReLoop verrait la saisie de carte de plus près.
- Payer sans page hébergée (carte envoyée à notre API) : interdit (conformité), inutile.
