# ADR-007 — Pipeline temps réel : Kafka, Spark Structured Streaming, Delta, garanties de livraison

**Statut** : acceptée — **Volet** : 4 (Données temps réel) — **Exigences** : DOC-V4-01 à DOC-V4-06

## Contexte
Les services écrivent leurs événements dans une **outbox transactionnelle** (ADR-006). Il faut les transporter, les valider, les dédupliquer, calculer
des indicateurs et des alertes en quasi temps réel, et survivre à l'arrêt de n'importe quel composant sans perdre ni dupliquer d'information.

## Options
| Question | Option retenue | Alternatives écartées |
|---|---|---|
| Transport | **Kafka (KRaft, 1 courtier, 3 partitions par topic)** ; clé = `aggregate_id` (l'ordre d'une même commande est conservé) | lecture directe des tables (couple les services) ; RabbitMQ (pas de relecture) |
| Publication | **Relais d'outbox** dédié, qui se connecte avec le rôle d'exécution de chaque service (jamais un rôle plus large) | publication dans la transaction métier (indisponibilité de Kafka = commandes refusées) |
| Traitement | **Spark Structured Streaming** 4.0.5, un seul programme, 4 requêtes, checkpoints persistants dans MinIO | Flink (hors périmètre du cours) ; consommateur Python maison (pas de fenêtres/état/watermark) |
| Stockage | **Delta Lake 4.0.1** sur MinIO (4 zones : raw, staging, curated, consumption) | Parquet nu (pas de transactions, ni de voyage dans le temps) |
| Niveau de garantie | **Effet exactly-once par écritures idempotentes** au-dessus d'une livraison **at-least-once** | exactly-once de bout en bout (transactions Kafka + 2PC vers PostgreSQL : disproportionné) |

## Décision
1. **Relais → Kafka : at-least-once.** `published_at` n'est posé qu'après l'accusé de réception (`acks=all`, producteur idempotent). Un arrêt entre l'envoi et la validation SQL renvoie le lot : doublon possible, **jamais de perte**.
2. **Kafka → Spark : at-least-once** (offsets dans le checkpoint, validés à la fin du lot).
3. **Chaque écriture est idempotente**, donc un lot rejoué ne change pas le résultat :
   - Delta : `txnAppId` + `txnVersion = batch_id` (un lot déjà validé n'est pas ajouté deux fois) ;
   - `curated` : insertion « seulement si l'`event_id` est absent » (déduplication dans le lot, puis contre la table) ;
   - consommation : `MERGE INTO` sur la clé naturelle (fenêtre, produit×entrepôt, clé d'alerte) ;
   - PostgreSQL `analytics` : `INSERT … ON CONFLICT DO UPDATE` sur la clé naturelle ; compteurs de qualité gardés par `last_batch_id < nouveau lot` ;
   - le **stock est recalculé en entier** pour les clés touchées (somme de tous les deltas de `curated`), jamais incrémenté.
4. **Temps événementiel** (`occurred_at`) pour les fenêtres d'une minute ; **watermark de 10 minutes**. Un événement plus tardif **reste dans `curated`** (rien n'est perdu) mais ne modifie plus une fenêtre déjà close ; il est compté comme « tardif ». Un batch de réconciliation (`spark-batch`) recompte tout depuis `curated` et **prouve** que l'écart avec le streaming s'explique entièrement par ces événements tardifs.
5. **Validation à l'entrée** (JSON, UUID, type connu, version, date ISO non future, identifiants non vides, champs du payload par type) ; tout rejet va en **quarantaine** avec la liste des motifs, jamais perdu silencieusement.
6. **Reprise** : si une requête s'arrête, le programme sort en erreur ; `restart: unless-stopped` le relance et chaque requête reprend à son checkpoint. Testé par arrêt brutal (`docker kill`) pendant l'arrivée d'événements.
7. **Signe de vie** : un listener enregistre un battement à chaque déclenchement, **lot vide compris** ; la fraîcheur affichée n'est pas l'âge du dernier lot (qui vieillit sans trafic) mais l'âge du dernier battement.

## Conséquences
- Pas de transaction distribuée ; la cohérence est **à terme** (quelques secondes de latence mesurées par le signe de vie et le retard Kafka).
- Les événements tardifs ne corrigent pas les fenêtres déjà closes du streaming : seul le batch les reflète (écart documenté et chiffré).
- Le « seuil de stock bas » du pipeline est une règle d'analyse (disponible ≤ 5, configurable `LOW_STOCK_UNITS`), pas le seuil de réapprovisionnement propre à chaque ligne du service inventory ; les deux peuvent diverger.
- Un seul courtier Kafka et PLAINTEXT (poste de développement) : ni haute disponibilité, ni chiffrement, ni authentification Kafka. À durcir avant toute exposition.
- Un seul nœud Spark en mode local : pas de test de montée en charge ni de répartition.
