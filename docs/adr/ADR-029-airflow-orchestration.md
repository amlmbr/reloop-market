# ADR-029 — Apache Airflow : orchestration et supervision du pipeline Kafka et Spark Streaming

Date : 2026-12-09 · Statut : accepté et appliqué (demandé par l'utilisateur)

## Contexte
Le temps réel (outbox -> Kafka -> Spark Structured Streaming -> lac MinIO et PostgreSQL) tourne en continu, sans planificateur ni tableau des dépendances.
L'utilisateur demande Apache Airflow comme orchestrateur avec Kafka et Spark Streaming.

## Décision
- Airflow 2.10.5 (image officielle `apache/airflow:2.10.5-python3.12`, complétée par `confluent-kafka` 2.16.1), exécuteur local, base PostgreSQL dédiée
  (`airflow-postgres`, volume propre, aucun port publié). Profil Compose **`orchestration`**, démarré à la demande (environ 1,4 Go de mémoire) :
  `docker compose --profile core --profile data --profile orchestration up -d`. Interface : `http://127.0.0.1:18085`.
- Deux DAGs, **en lecture seule**, sans aucun identifiant (Kafka en clair sur le réseau Compose, Spark expose ses métriques sans authentification) :
  - `reloop_pipeline_monitor` (toutes les 5 minutes) : topics Kafka présents avec leurs 3 partitions et débit observé ; application Spark en cours et quatre requêtes de
    streaming vivantes (latence). Échoue, donc rouge dans l'interface, au moindre défaut.
  - `reloop_event_contract_check` (toutes les 15 minutes) : relit les derniers messages de chaque topic et les confronte au contrat `envelope.v1.json` ; voit le problème
    côté producteur, avant qu'un type d'événement inconnu du pipeline ne parte en quarantaine.
- La logique est en fonctions pures (`dags/reloop_checks.py`), testées sans Airflow (15 tests) ; un test vérifie que le pipeline et le contrat déclarent les mêmes types d'événements.

## Vérifié (2026-12-09, pile réelle)
- Les deux DAGs se chargent sans erreur et s'exécutent. Supervision : réussie (Kafka 42 323 événements, quatre requêtes Spark en vie). Contrat : **échoue à raison** sur
  6 messages sur 198 laissés par les scénarios de panne (type `order.exploded`, champs absents, JSON invalide), exactement ce qu'il doit détecter.

## Ce qu'Airflow ne fait pas
- Il **supervise** le streaming, il ne le démarre ni ne l'arrête : monter le socket Docker dans Airflow donnerait à un conteneur un accès administrateur à la machine.
  Les traitements ponctuels (`spark-batch`) restent lancés à la main.
- Pas d'authentification : l'interface n'est publiée que sur la boucle locale et chaque visiteur y est administrateur. À ne jamais exposer sans une vraie authentification
  (Keycloak). Aucun compte, aucun mot de passe n'a été créé.
- Pas de notification (courriel, messagerie) ; Kubernetes (ADR-024) n'inclut pas Airflow.
- Après un scénario de panne, le contrôle de contrat reste rouge tant que les messages invalides sont dans les 200 derniers de leur topic.

Preuves : `Backend/data/airflow/tests`, exécutions `airflow dags test` sur la pile (`docs/evidence/airflow-20261209.txt`).
