# Disponibilité, pannes et reprises (C1.4) — ce qui est démontré, et son périmètre

> État du 2026-11-20. **Aucune haute disponibilité n'est revendiquée** : chaque composant tourne en **une seule instance**, sans réplication. Ce document décrit les pannes **réellement provoquées**, la reprise **observée**, les dépendances critiques et ce qui n'a pas été testé. Preuves : `docs/evidence/migration-nginx-20261120/`, `docs/evidence/cloture-20261120/`, tests cités.

## 1. Pannes provoquées et reprises observées
| Panne volontaire | Comportement observé | Reprise | Preuve (test) |
|---|---|---|---|
| `payment-service` arrêté (`stop`) ou **gelé** (`pause`) | la gateway répond `503 UPSTREAM_UNAVAILABLE` (arrêt : réponse immédiate) ou `504 UPSTREAM_TIMEOUT` (gel : délai de lecture de 10 s), format Problem, sans pile ; les autres routes restent disponibles | redémarrage du service : routes de nouveau servies | `test_stopped_or_frozen_upstream_gives_a_clean_problem_within_bounded_time` |
| `stock-service` arrêté pendant une commande | réponse maîtrisée en < 30 s, jamais « payée » sans réservation ; le **circuit breaker** de `orders-service` s'ouvre | au redémarrage la **Saga reprend seule** (commande menée à `PAID` une fois le disjoncteur refermé) | `test_inventory_outage_opens_the_circuit_then_saga_resumes_after_restart_of_orders`, `test_inventory_outage_gives_a_controlled_answer_through_nginx_then_recovers` |
| Paiement : résultat inconnu / délai dépassé | la commande reste `PAYMENT_PENDING`, le stock reste réservé ; **rien n'est traité comme un refus** | rapprochement automatique, un seul paiement réussi | `test_unknown_payment_result_is_reconciled_not_refused`, `test_payment_timeout_is_reconciled_without_double_payment` |
| Compensation interrompue | l'état « compensation en attente » reste visible | rejouée | `test_interrupted_compensation_stays_visible_and_is_replayed` |
| Validateur JWT (`gateway-auth-service`) arrêté | **toute** route protégée répond `503 AUTH_UNAVAILABLE` (échec fermé, `Retry-After: 2`) ; CORS préflight et `liveness` restent servis ; `readiness` = DOWN | redémarrage : le validateur recharge ses clés JWKS, l'accès revient | `test_validator_down_fails_closed_with_a_controlled_503_and_recovers` |
| Service recréé avec une **autre adresse IP** | NGINX résout le nom Docker à chaque requête (`valid=5s`) | route de nouveau servie en < 20 s, sans rechargement | `test_destination_is_resolved_again_after_a_service_changes_address` |
| Kafka arrêté | les commandes continuent (l'**outbox** garde les événements) | au retour de Kafka tout est publié **une seule fois** | `test_kafka_outage_does_not_lose_events_the_relay_catches_up` |
| Arrêt **brutal** de Spark pendant des événements | aucun événement perdu ni dupliqué | reprise sur checkpoint : états exacts | `test_hard_kill_of_spark_loses_nothing_and_duplicates_nothing` |
| Arrêt de Docker Desktop (non provoqué, constaté le 2026-11-20) | tous les conteneurs arrêtés | `docker compose --profile core --profile data --profile observability up -d` : pile revenue, **volumes intacts** (bases, lac, jeux de données), aucun rechargement de données | observation, `docs/evidence/migration-nginx-20261120/RAPPORT.md` §9 |
| Alerte « service hors service » (Grafana) | `payment-service` arrêté → cible `up=0` → alerte déclenchée | redémarrage → alerte résolue | `test_stopping_a_service_turns_it_down_in_prometheus_and_fires_the_grafana_alert` |
| Sauvegarde et restauration | sauvegarde de PostgreSQL et MongoDB, restauration dans des cibles jetables isolées | empreintes identiques, privilèges conservés | `scripts/backup_restore_check.py`, `docs/evidence/backup-restore-20261103T101922Z.md` |

## 2. Dépendances critiques (ce qui coupe quoi)
| Si ce composant est indisponible… | …alors |
|---|---|
| **NGINX** | plus aucune API publique (les services restent joignables en direct dans le réseau Docker) |
| **gateway-auth-service** | aucune route `/v1/**` (503 contrôlé) ; les services joints directement continuent de valider eux-mêmes les jetons |
| **Keycloak** | aucune nouvelle connexion ; les jetons déjà émis restent valides jusqu'à leur expiration ; le validateur et les services gardent leurs clés JWKS pendant leur durée de vie (300 s côté validateur : **tests unitaires**, pas de test d'intégration de cette panne) |
| **PostgreSQL** | commandes, stock, paiement, indicateurs, réparations, assistant : **non testé** (panne de base non provoquée) |
| **MongoDB** | catalogue GraphQL : **non testé** ; `readiness` du catalogue passe à DOWN (test unitaire de la sonde) |
| **Kafka / Spark / MinIO** | le métier continue (outbox) ; les indicateurs ne se rafraîchissent plus (voir `age_seconds` de `/v1/dashboard/pipeline`) |
| **Ollama (Llama)** | l'assistant bascule/affiche l'état du fournisseur ; Azure/Foundry n'a jamais été exécuté (`NOT_CONFIGURED`) |

## 3. Limites de disponibilité (à dire telles quelles)
- **Une instance** de chaque service, de NGINX, du validateur, de Keycloak, des bases, de Kafka : pas de réplication, pas de bascule automatique, pas d'équilibrage de charge entre instances.
- La **limitation d'appels** est locale à l'instance NGINX (compteurs en mémoire partagée de l'instance).
- Aucune panne de **base de données** ni de **Keycloak** n'a été provoquée en intégration.
- La reprise après arrêt de Docker repose sur la **politique de redémarrage** de Compose et sur les volumes locaux : pas de sauvegarde distante, pas de reprise sur un autre poste.
- Aucune démonstration de montée en charge horizontale : les mesures de latence (≈ 13 ms p50 via la gateway) sont des mesures locales, pas un benchmark.
