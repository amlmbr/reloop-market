# ADR-002 — MongoDB pour le catalogue

**Statut** : acceptée — **Volet** : 1 — **Exigence** : DOC-V1-01, DOC-CAT-01

## Contexte
Les pièces n'ont pas les mêmes caractéristiques (une pompe : tension, débit, pression, dimensions ; une carte : référence
fabricant, connecteurs, révision ; un capteur : type de mesure, plage, alimentation). Les fiches évoluent (documents,
compatibilités, images) sans contrepartie transactionnelle forte avec le stock.

## Options
| Option | Pour | Contre |
|---|---|---|
| **MongoDB** | schéma souple par catégorie, index texte, validation JSON Schema | pas de FK ; cohérence avec PostgreSQL à la charge du code |
| PostgreSQL + JSONB | un seul moteur | le sujet demande un moteur NoSQL ; moins de souplesse de recherche texte |
| Cassandra | volumétrie | requêtes ad hoc (recherche, filtres) peu adaptées |

## Décision
MongoDB 7 pour `reloop_catalog.catalog`, propriétaire **exclusif** : `catalog-service` (GraphQL). Le schéma souple est **encadré**
par un validateur JSON Schema (`strict`, `error`) dont les attributs obligatoires dépendent de la catégorie (`anyOf`), doublé
d'une validation Python. `product_id` est attribué côté serveur par un compteur atomique (`$inc` sur `counters`) :
jamais `max()+1` ; les trous de séquence sont acceptés. Aucun stock dans MongoDB.

## Conséquences
- Lien avec PostgreSQL = `product_id`, **vérifié par le code** (aucune des deux bases ne le garantit).
- Deux comptes : `catalog_owner` (init, seeds) et `catalog_svc` (rôle personnalisé : pas d'index, pas de `collMod`, pas de drop).
- Archivage plutôt que suppression pour toute référence publiée ou commandée.
- Risque : dérive de schéma — atténué par le validateur et par les tests d'intégration. Plan B : JSONB dans PostgreSQL.
