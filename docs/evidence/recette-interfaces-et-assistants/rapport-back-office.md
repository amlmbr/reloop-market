# Rapport back-office (`Frontend/apps/admin`, port 8082)

État au 2026-12-16, branche `recette-anomalies-20261216`, non poussée. Statuts : voir le [rapport front-office](rapport-front-office.md) (**vérifié** = suite navigateur complète sur la version finale `092a878` : 218 réussis, 2 ignorés, 0 échec, `suites/final-navigateur.log`).

## Écrans

| Écran | Route | Rôles qui lisent / agissent | Fonctionnalité | Vérification | Résultat | Preuve | Anomalie ou limite |
|---|---|---|---|---|---|---|---|
| Vue d'ensemble | `/` | admin, catalog_manager, analyst, logistics | indicateurs, graphiques | `admin-overview` 16 | **vérifié** | passe complète | — |
| Catalogue | `/catalog` | tous (écriture : admin, catalog_manager) | produits, photos | `admin-products` 7, `admin-product-photo` 6 | **vérifié** | passe complète (1 échec avant correction) | échec de la photo **expliqué et corrigé** (bilan §2) |
| Commandes | `/orders` | admin, analyst, logistics, sales | liste, détail, transitions, annulation | `admin` 23 ; suite `services` | **vérifié** | passe complète | — |
| Stock, entrepôts, exemplaires | `/logistics` | admin, analyst, logistics, catalog_manager (lecture) | niveaux, mouvements, réservations, exemplaires | `admin` ; suites `services` et `repairs` | **vérifié** | idem | — |
| Observabilité | `/observability` | admin | santé des services | `admin` | **vérifié** (affichage) | passe complète | — |
| Alertes | `/alerts` | admin, analyst (lecture), logistics | traitement des incidents | `admin-alerts` 5 ; suite `data` (15 tests du centre d'alertes) | **vérifié** | passe complète (1 échec avant correction) ; `suites/data-01fa2db.log` | échec dû au test, **corrigé** (bilan §2) |
| Livraisons (affectation) | `/deliveries` | admin, logistics (écriture), analyst | préparation, affectation, réaffectation | `admin-deliveries` 2 ; suite `services` : 13 tests, dont 2 d'affectations simultanées | **vérifié** | `suites/services.log` | — |
| **Espace livreur** | `/courier` | **courier** | mes missions, prise en charge, début, confirmation, incident | `admin-deliveries` ; suite `services` | **vérifié** | idem | application native non exécutée |
| Réparations | `/repairs` | admin, sales, logistics, analyst | dossiers, correspondance, décision | `admin-repairs` 9 ; suite `repairs` 81 | **vérifié** | passe complète ; `suites/repairs.log` | 503 rare : atténué, ouvert |
| Approvisionnements | `/procurement` | admin, sales, logistics, analyst (approbation : admin) | plan d'achats, brouillons | `admin`, `admin-assistant` 6 ; intégration assistant | **vérifié** | idem | fournisseurs simulés |
| Réceptions | `/receipts` | admin, logistics (écriture), analyst | import, contrôle | `admin-receipts` 3 | **vérifié** | passe complète | — |
| Rapports | `/reports` | tous les rôles internes ; chiffre d'affaires : admin, analyst | rapports, hebdomadaire | `admin-reports` 5, `admin-weekly-report` 6 | **vérifié** | passe complète | — |
| Assistant | `/assistant` | tous les rôles internes | questions, navigation, brouillons | `admin-assistant` 6, `admin-assistant-navigation` 8 ; intégration 142/142 ; recette réelle 27/27 | **partiel** | `assistants/image-finale-2/` | un document voisin peut être présenté pour une question non couverte ; un message de navigation peut citer des noms internes |
| Réglages | `/settings` | tous les rôles internes | préférences | `theme-admin` 5 | **vérifié** | passe complète | — |
| Affichage téléphone | toutes pages | — | tiroir, barre basse | `admin-responsive` 9 | **vérifié** | passe complète | émulation |

## Espace livreur : où et comment

- Application **back-office** (`http://localhost:8082`), route **`/courier`**, entrée de navigation **« Mes livraisons »**.
- Rôle Keycloak **`courier`** (comptes de démonstration `courier.a`, `courier.b`). Un compte livreur sans autre rôle est **redirigé vers `/courier`**.
- Actions : voir ses missions, prise en charge, début de livraison, confirmation (jamais plus que la quantité commandée), incident, historique. Aucun droit d'administration.
- Preuves (`test_deliveries.py`, suite `services`) : un livreur ne voit et ne modifie que ses missions ; affectation par le personnel habilité, réaffectation tracée ; transitions hors ordre refusées ; six affectations simultanées : un seul livreur ; capacité d'un livreur jamais dépassée.

## Alertes : qui calcule, qui traite

Voir le [bilan technique](bilan-technique.md), section Alertes.
