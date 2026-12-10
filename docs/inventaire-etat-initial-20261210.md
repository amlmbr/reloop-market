# Inventaire réel de l'état initial — 10 décembre 2026

Point de départ du chantier « livraison, réparations, agents, alertes, architecture Lambda » (prompt `ReLoop_Prompt_Complet_Lambda_Alertes_Reporting.md`). Tout ce qui suit a été relu dans le code et la pile, pas repris de la mémoire.

## État du code et de la pile
- Commit de départ : `263dfe1` (branche `structure-backend-frontend-android`), arbre propre. Retour arrière : `git checkout 263dfe1`.
- Pile Docker (profil `core`) relancée après un redémarrage du poste : postgres 16.6, mongo 7.0.16, keycloak 26.8.1, NGINX 1.28.3, orders / stock / payment (Java 21), catalog / repairs / assistant / auth / gateway-auth (Python 3.12), outbox-relay, spark-streaming 4.0.5 ; Kafka, MinIO, Prometheus, Grafana, Tempo : profils `data` et `observability` (non relancés pour l'inventaire).
- Dernières preuves : `docs/evidence/regression-react-native-pur-20261210.txt` (services 394, repairs 74, assistant 116, auth 77, data 39, db 143, navigateur 186/187 puis corrigé).

## Commande de test n° 113 : cause
La commande n° 113 a été passée depuis un téléphone (essai Android demandé) **hors de toute exécution de test**. Le garde d'exécution (`tests/run_guard.py`) ne nettoie que ce qu'une exécution possède : cette commande n'avait pas de propriétaire et est restée. Les tests `test_seed_volumes` et `test_seed_is_flagged_synthetic` comptaient **toutes** les lignes de la base partagée (70 commandes, tout « synthétique ») : ils échouaient dès qu'une commande réelle existait. Une exécution de test interrompue au mauvais moment produit le même résidu. La suppression a rétabli l'état mais ne prouve rien sur le mécanisme.
Correction : ces tests comptent maintenant le jeu synthétique seulement ; un test (`test_real_orders_never_pose_as_seed`) vérifie qu'une commande réelle ne se confond jamais avec le jeu synthétique et signale son identifiant. Limite : le test ne crée pas lui-même de commande réelle (les suites `services` le font déjà et la purgent).

## Fonctions réalisées, partielles, absentes
| Domaine | État réel | Preuve / emplacement |
|---|---|---|
| Catalogue, commande, paiement, stock, Saga, idempotence | réalisé, vérifié | suites `services` (394), `db`, `contract` |
| Paiement Stripe test | réalisé contre un faux Stripe local ; vrai Stripe **non vérifié** | ADR-030 |
| Livraison | **partielle** : une table `shipments` (un envoi par commande payée, ticket `LIV-…`, états TICKET_ISSUED / PICKED_UP / DELIVERED / CANCELLED, annulation avant prise en charge) ; transporteur simulé | ADR-028, migration orders V3 |
| Livreurs, disponibilités, affectation, réaffectation, tentatives, incidents, preuve de livraison | **absent** (aucun rôle `courier` dans Keycloak, aucune table) | — |
| Espace livreur (téléphone) | **absent** | — |
| Rubrique Livraisons du back-office | **absente** | — |
| Réparations A1–A5, multi-pièces (V2 pièces additionnelles) | réalisé, vérifié ; flux encore limités à la pièce principale à contrôler | `Backend/services/repairs-service`, A1–A5 |
| Champs de demande : quantité, urgence, échéance, documents | **absents** (la demande porte équipement, symptôme, pièces) | modèle `repair_requests` |
| Atelier (vue interne des dossiers) | partielle (page Réparations du back-office) | `Frontend/apps/admin/src/pages/RepairsPage.tsx` |
| Assistants client et interne, routeur LLM, réceptions, rapports | réalisés, vérifiés (Llama local ; Azure/Foundry NOT_CONFIGURED) | ADR-016/017/018/019 |
| Alertes | **partielles** : table `analytics.alerts`, alerte de stock bas et pics de commandes / échecs de paiement calculés par Spark | `Backend/data/streaming/pipeline.py` |
| Centre d'alertes (acquittement, affectation, commentaires, droits) | **absent** | — |
| E-mails d'équipe, capture SMTP, worker d'envoi, abonnements | **absents** (aucun Mailpit ni SMTP dans le dépôt) | — |
| Apache Flink | **absent** | — |
| Architecture Lambda (batch recalculé + vue provisoire + fusion) | **absente** : Spark streaming + `spark-batch` de rapprochement existent, sans contrat de consolidation | ADR-007 |
| Rapport hebdomadaire du chiffre d'affaires (DAG Airflow + calcul Spark + exports) | **absent** : les DAG existants sont des contrôles (contrat d'événements, état du pipeline) ; l'assistant produit des rapports hebdomadaires calculés par code, pas par un DAG Spark | `assistant-service/app/services/reporting.py` |
| Matrice des 5V mesurée | **absente** | — |
| Sous-titres synchronisés, Échap sur le film, focus | à rétablir (retirés avec le passage en React Native pur) | voir section 10 du prompt |

## Ordre de réalisation retenu (réversible, par incréments testés)
1. Livraison : contrat OpenAPI, migration orders V4 (livreurs, affectations, événements, incidents, preuve), machine à états contrôlée par le serveur, rôle `courier`, affectation avec concurrence, interfaces (Livraisons du back-office, suivi client, espace livreur).
2. Réparations : quantité, urgence, échéance, documents ; cohérence multi-pièces ; vue atelier.
3. Alertes : centre d'alertes et droits, e-mails (Mailpit + worker + outbox), puis job Flink et contrat Lambda.
4. Rapport hebdomadaire Airflow/Spark, matrice des 5V, preuves C1.4 / C2.4, documents finaux.
Les charges lourdes (Flink, Spark, Airflow) ne tournent jamais en même temps que les suites de tests ; noms de projet Compose explicites pour les essais isolés.

## Ce qui ne sera pas déclaré
Aucun résultat « tout fonctionne ». Les éléments non terminés seront qualifiés *partiel* ou *non développé* dans la matrice finale. A7, A10, MCP, Foundry : statut documenté, non ajoutés sans besoin établi.
