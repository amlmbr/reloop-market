# payment-service : paiements et remboursements

**Rôle** : crée et suit les paiements d'une commande, gère les remboursements et, en option, le paiement hébergé Stripe en **mode test**. **Aucun paiement réel n'existe** : les montants sont simulés ou en mode test.

| | |
|---|---|
| Technologie | Java 21, Spring Boot 4 |
| Port | `8003` |
| Données | PostgreSQL, schéma `payments` (migrations V1 paiements, V2 remboursements, V3 fournisseur Stripe) |
| Dépend de | Keycloak (jetons) ; appelé par `orders-service` |
| Publie | `payment.succeeded`, `payment.declined`, `payment.refunded` (table `outbox_events`, relais vers Kafka) |

## Ce qu'il fait
- **Paiement simulé** (par défaut) : accepté, ou refusé au-dessus d'un seuil réglable (`RELOOP_PAYMENTS_DECLINE_ABOVE_CENTS`) pour démontrer les échecs.
- **Stripe, mode test** (ADR-030) : `POST /v1/payments/{id}/checkout-session` crée une page de paiement hébergée ; le retour passe par le webhook `POST /v1/payments/webhooks/stripe` dont la **signature est vérifiée**. Le vrai Stripe n'a pas été vérifié (clés `sk_test_` et `whsec_` à fournir dans `.env`) ; un faux Stripe de test existe (`scripts/stripe_stub.py`).
- **Remboursements** : `POST /v1/payments/{id}/refund`, avec contrôle du montant déjà remboursé.
- Chaque écriture est idempotente (clé `Idempotency-Key`).

## API
`GET /v1/payments/{id}` · `POST /v1/payments/{id}/checkout-session` · `POST /v1/payments/{id}/refund` · `POST /v1/payments/webhooks/stripe` (public, signé). Contrat : `Backend/contracts/openapi/reloop-api.v1.yaml`.

## Configuration
`SPRING_DATASOURCE_*`, `RELOOP_SECURITY_ISSUER`, `RELOOP_SECURITY_JWKS_URI`, `RELOOP_PAYMENT_PROVIDER` (`SIMULATED` ou `STRIPE`), `RELOOP_PAYMENTS_SIMULATION_ENABLED`, `RELOOP_PAYMENTS_DECLINE_ABOVE_CENTS`, `PAYMENT_RETURN_URL_WEB`, `PAYMENT_RETURN_URL_NATIVE`. Les clés Stripe ne sont jamais écrites dans un fichier versionné.

## Lancer et tester
```bash
docker compose --profile core up -d --build payment-service
python scripts/maven_test.py payment-service
.venv/Scripts/python -m pytest tests/integration/services -q -p no:cacheprovider
```

## Voir aussi
ADR-030 (Stripe, mode test), `docs/runbooks/paiement-stripe-test.md`.

## Structure du code (JPA, ADR-040)
`com.reloop.payment` : `controller/` → `service/` (`PaymentService` + `PaymentServiceImpl`) → `repository/` (`PaymentRepository`, verrou de ligne par commande) → `entity/` (`Payment` racine d'agrégat, `PaymentAttempt`) ; `client/` (`StripeGateway`, mode test), `security/` (signature des webhooks, droits), `mapper/`, `dto/`, `config/`.
Un paiement par commande (`UNIQUE order_id`), une seule tentative réussie par paiement (index unique), événement d'outbox dans la même transaction. Tests d'intégration sur base jetable : `src/test/java/com/reloop/payment/persistence` (succès, refus puis nouvelle tentative explicite, résultat inconnu résolu, remboursement rejouable, 6 demandes simultanées = un seul paiement). Détail : `docs/architecture/structure-java-jpa.md`.
