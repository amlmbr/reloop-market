# outbox-relay : de l'outbox transactionnelle vers Kafka

**Rôle** : lit les tables `outbox_events` de chaque service (commandes, stock, paiements, réparations) et publie les événements dans Kafka. Il garantit qu'un événement métier n'est **jamais perdu** même si Kafka est arrêté (patron *transactional outbox*, ADR-006).

| | |
|---|---|
| Technologie | Python (`relay.py`), `confluent-kafka` |
| Profil | `data` ; aucun port publié ; mesure `outbox_relay_pending` (événements en attente) pour Prometheus |
| Dépend de | PostgreSQL, Kafka |

## Vue d'ensemble
**Pourquoi** : écrire en base **et** publier dans Kafka ne peut pas être atomique. L'**outbox** règle le problème : le service écrit l'événement dans sa base (même transaction), ce relais le publie ensuite (producteur idempotent, `acks=all`) puis le marque publié. Si Kafka est arrêté, les événements attendent dans l'outbox et partent **une seule fois** au retour (alerte Grafana « Événements bloqués dans l'outbox » après 1 minute).

## Garanties
- Chaque service est lu avec **son propre rôle d'exécution** (`orders_svc`, `inventory_svc`, `payments_svc`, `repairs_svc`), jamais un rôle plus large.
- Un événement est marqué `published_at` seulement **après** l'accusé de réception de Kafka (`acks=all`, producteur idempotent). Si le relais s'arrête entre l'envoi et le marquage, l'événement repart : niveau **au moins une fois** ; le pipeline Spark dédoublonne par `event_id`.
- Reprise automatique après arrêt brutal de Kafka ou du relais (testée).

## Configuration
`KAFKA_BOOTSTRAP`, `PG_HOST`, mots de passe des rôles de service (variables `PG_*_SVC_PASSWORD`, depuis `.env`).

Voir ADR-006, ADR-007, `docs/architecture/data-platform.md`.
