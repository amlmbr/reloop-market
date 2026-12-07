# ADR-006 — Saga orchestrée, idempotence et outbox transactionnelle

**Statut** : acceptée — **Volet** : 3 (Plateforme & API) — **Exigence** : DOC-V3-05, DOC-V3-06

## Contexte
Une commande touche trois services (catalogue, stock, paiement) qui ont chacun leur base : aucune transaction ACID globale n'est possible. Si le paiement échoue,
le stock réservé doit être rendu ; si la même demande arrive deux fois, elle ne doit réserver qu'une fois ; un timeout ne prouve pas un refus.

## Options
| Option | Pour | Contre |
|---|---|---|
| Transaction distribuée (2PC / XA) | semble atomique | couplage, verrous longs, indisponibilité en cascade, hors sujet du cours |
| Saga **chorégraphiée** (événements Kafka) | découplée | flux difficile à suivre ; dépend d'une infra (Kafka) non disponible à cet incrément |
| **Saga orchestrée** par orders-service, état en base | état visible et rejouable, testable sans Kafka | orders-service connaît le déroulé |

## Décision
- **Saga orchestrée et persistante** dans `orders-service` (`saga_instances`) ; chaque étape est une requête **idempotente** (`Idempotency-Key` déterministe) ; compensation = libération de la réservation.
- **Idempotence par (scope, acteur, clé)** avec empreinte SHA-256 du corps canonique ; stockée dans la même transaction que l'effet pour inventory/payment, et par points de reprise pour orders (flux multi-étapes).
- **Outbox transactionnelle** : l'événement est écrit avec la donnée ; la publication (at-least-once, `event_id` pour dédupliquer) est confiée à un relais (incrément 4).
- **Jamais de refus sur timeout** : état `PAYMENT_UNKNOWN`, réconciliation par consultation.
- **Verrou optimiste sur la saga** pour interdire deux exécutants simultanés.
- Resilience4j en **API programmatique** (pas d'intégration Spring dédiée) : compatibilité sûre avec Spring Boot 4.1.

## Conséquences
- Cohérence **à terme** entre services (fenêtres où la commande est `PAYMENT_PENDING` avec stock réservé) ; la réservation expire (30 min) si tout échoue.
- Complexité d'exploitation : sagas bloquées visibles (`/v1/diagnostics`, `GET /v1/orders/{id}` → `saga`).
- Risque résiduel : paiement réussi + réservation perdue → intervention manuelle (explicitement visible).
- Plan B : chorégraphie via Kafka une fois l'incrément 4 réalisé.
