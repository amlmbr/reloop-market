# Migration JPA / Hibernate + Lombok des services Java — preuves (2026-12-15)

Décision : [ADR-040](../../adr/ADR-040-couches-jpa-et-lombok.md). Structure réelle : [structure-java-jpa.md](../../architecture/structure-java-jpa.md). Révision de départ **`2e932b3`** (branche `structure-backend-frontend-android`) ; travail dans un espace isolé (`git worktree`, branche `refonte-java-jpa`), étiquette de sauvegarde `sauvegarde-avant-refonte-java-20261215`. Rien n'a été poussé. La pile Docker en cours d'utilisation n'a pas été touchée pendant la migration du code.

## Anomalie connue, NON résolue (à ne pas confondre avec le résultat de cette migration)
503 intermittent `repairs-service → stock-service` (`BatchGetAvailability`, premier appel après redémarrage de stock-service, plus de 2 s) : voir `docs/evidence/diagnostic-20261213/README.md`. L'instrumentation gRPC ajoutée par `a2b230d` (`GrpcAuthInterceptor`, `inventory_grpc.py`) est **conservée telle quelle** ; délais et nouvelles tentatives **non modifiés**. Une passe verte, avant ou après cette migration, ne prouve pas que l'anomalie est corrigée.

## 1. Référence avant (2e932b3) — JUnit, Maven dans Docker (`scripts/maven_test.py`)
`junit-avant-2e932b3.log` : `reloop-common` 10, `stock-service` 10, `payment-service` 13, `orders-service` 27 = **60 tests, 0 échec** (`BUILD SUCCESS`).

## 2. Après — JUnit, dont les tests d'intégration sur PostgreSQL réel jetable
Base jetable (`scripts/java_sandbox.py`, recréée à chaque passage) : rôles, schémas et privilèges produits par le **même** bootstrap SQL que la pile, tables par les **mêmes** migrations Flyway (image `flyway/flyway:11.3.4`, rôle propriétaire de chaque schéma), service connecté avec son rôle d'exécution (`*_svc`, sans DELETE hors idempotence/outbox, sans UPDATE sur les historiques), Hibernate en `validate`. C'est donc aussi le test « **base neuve** » : migrations rejouées depuis zéro à chaque passage.

| Module | Avant | Après | dont intégration (PostgreSQL) |
|---|---|---|---|
| reloop-common | 10 | **17** | 7 (jsonb, idempotence : rejeu / corps différent / purge / annulation de clé, outbox transactionnelle) |
| payment-service | 13 | **21** | 8 (succès, refus + nouvelle tentative explicite, inconnu résolu, remboursement rejouable, 6 demandes simultanées = 1 paiement) |
| stock-service | 10 | **26** | 16 (capacité, jamais au-delà du disponible, retour arrière complet, **8 réservations concurrentes = 3 réussies exactement**, libération / consommation une seule fois, expiration, exemplaires : qualité, réparation, déclencheur SQL, installation, pagination, flux) |
| orders-service | 27 | **39** | 12 (saga complète, refus de stock, paiement refusé + compensation, résultat inconnu réconcilié + bail unique, annulation remboursée une fois, transitions, livraison de bout en bout, droits d'objet, pagination, offres, panier) |
| **Total** | **60** | **103** | **43** |

Dernière passe complète : `junit-orders-apres.log` (reloop-common 17 + orders 39, `BUILD SUCCESS`) ; chaque commit a de plus rejoué toute la chaîne du crochet `ci/hooks/pre-commit` : secrets, en-têtes, types TypeScript, unitaires Python et JavaScript, contrats OpenAPI / événements, JUnit de tous les modules (« 14/14 étapes réussies »).

**Base EXISTANTE** (`junit-base-existante-copie.log`) : les mêmes 103 tests, rejoués avec `python scripts/maven_test.py --existing-db` sur une **copie** des schémas `orders`, `inventory` et `payments` de la pile réelle (`pg_dump` en lecture seule : 70 commandes, 386 mouvements, 62 paiements, historique Flyway jusqu'à V4 de chaque schéma ; la pile n'a ni été modifiée ni redémarrée) : **103 passés, 0 échec**, mappage Hibernate `validate` accepté par le schéma réellement en service. Cela prouve la compatibilité avec une base déjà utilisée ; ce n'est pas encore le démarrage des images sur la pile (voir §4).

Garde d'architecture : `pytest tests/contract/test_layering.py` → **28 passés** (pas de SQL ni d'entité dans un contrôleur, `@Entity` seulement dans `entity/`, plus de `JdbcClient`, `ddl-auto: none`, `open-in-view: false`).

Défauts attrapés par la vérification contre le schéma réel pendant la migration (corrigés, aucune assertion métier modifiée) : colonnes `SMALLINT` mappées en entier (`discount_percent`, 2 entités) ; `@Immutable` incompatible avec les colonnes remplies par la base ; recherche de livraison par numéro de commande (conversion de type) ; un test de ma propre écriture avec une inégalité fausse (`is_low`) corrigé dans le test, pas dans le code.

## 3. Garanties métier vérifiées (sur PostgreSQL réel)
Pas de double réservation et pas de réservation au-delà du disponible (test concurrent) ; idempotence des commandes, réservations, paiements (rejeu, corps différent → 409) ; saga et compensations (refus de stock, paiement refusé, annulation après paiement : remboursement **une** fois, libération **une** fois) ; cohérence donnée métier / outbox (même transaction, retour arrière commun) ; transitions des commandes, livraisons (états gardés, perdants concurrents) et exemplaires ; mouvements de stock (deltas, correlation, occupation de l'entrepôt dans l'événement) ; propriété des ressources (404 sur la commande d'un autre client, livreur limité à ses missions).

## 4. Pas encore vérifié (statut honnête)
| Point | Statut | Commande reproductible / raison |
|---|---|---|
| Images Docker reconstruites et démarrées (`orders-service`, `stock-service`, `payment-service`) sur la **base existante** de la pile réelle | **non exécuté** | demande l'accord de la session qui exécute la passe data : `docker compose --profile core build orders-service stock-service payment-service` puis redémarrage |
| `pytest tests/integration/services -q` (~5 min) et `tests/integration/repairs` sur la pile réelle (contrats REST, droits Keycloak, saga, concurrence, pannes) | **non exécuté** | idem |
| Parcours navigateur (Playwright `customer` / `admin`) | **non exécuté** | idem |
| Comparaison avant/après de requêtes critiques (`EXPLAIN`) sur données réelles | **non exécuté** | à faire après démarrage de la pile : requêtes de liste de commandes / livraisons, flux de mouvements |
| Contrats GraphQL / gRPC / événements | **vérifiés par construction** (aucun DTO ni schéma modifié, tests de contrat verts), **non rejoués de bout en bout** | suites `tests/contract` (vertes au commit) ; bout en bout avec la pile |
| Démarrage de l'application complète avec ses 3 beans Hibernate sur la vraie pile | **non exécuté** | les tests d'intégration démarrent le contexte Spring réel de chaque service sur la base jetable, mais pas l'image |

Limites connues : les timestamps `refunded_at`, `completed_at` (tentative), `certified_at`, `installed_at` viennent désormais de l'horloge applicative (avant : `now()` de la base) ; les verrous JPA sont des `FOR NO KEY UPDATE` ; le démarrage d'un service est plus long (Hibernate) — à mesurer sur la pile ; DTO conservés en `record` (écart assumé, ADR-040 §9).
