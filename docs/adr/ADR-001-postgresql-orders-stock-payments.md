# ADR-001 — PostgreSQL pour commandes, stock et paiements

**Statut** : acceptée — **Volet** : 1 (SQL & NoSQL) — **Exigence** : DOC-V1-01

## Contexte
Une commande réserve des pièces rares (parfois une seule en stock). Les quantités, montants et statuts doivent rester
exacts : vendre deux fois la dernière pièce est un défaut métier. Les données sont fortement relationnelles
(client → commande → lignes ; entrepôt → stock → réservations) et les invariants se prêtent à des contraintes déclaratives.

## Options
| Option | Pour | Contre |
|---|---|---|
| **PostgreSQL** | transactions ACID, CHECK/FK/index partiels, `UPDATE` conditionnel et verrous de ligne, partitionnement natif, JSONB pour l'outbox | passage à l'échelle d'abord vertical (puis réplicas de lecture) |
| MongoDB | schéma souple | invariants multi-documents plus lourds ; pas de FK ; mauvais ajustement à une réservation concurrente |
| Cassandra | écriture massive, disponibilité | cohérence à terme : inacceptable pour la dernière pièce |

## Décision
PostgreSQL 16 (CP dans CAP/BASE : on préfère refuser une réservation ambiguë plutôt que sur-vendre).
Un serveur, **une base `reloop`, un schéma et deux rôles par service** (`*_owner` pour Flyway, `*_svc` pour l'exécution).
Aucune FK, aucune jointure entre schémas ; `search_path` fixé par rôle ; `PUBLIC` sans droit.

## Conséquences
- Invariants garantis par la base : `reserved ≤ on_hand`, `on_hand ≥ 0`, transitions de statut, capacité d'entrepôt,
  un seul paiement réussi par paiement, une seule réservation vivante par commande (tests : `tests/integration/db`).
- La cohérence **entre** services n'est pas ACID : elle repose sur la Saga, l'idempotence et l'outbox (incrément 2).
- Passage à l'échelle : monter en puissance, puis réplicas de lecture ; le partitionnement est appliqué à `inventory.stock_movements`
  (journal append-only) — voir [ADR-004](ADR-004-schema-adaptations.md).
- Plan B : isoler un schéma dans son propre serveur (les services n'utilisent déjà qu'une connexion propre).
