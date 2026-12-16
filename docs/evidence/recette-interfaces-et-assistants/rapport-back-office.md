# Rapport back-office (`Frontend/apps/admin`, port 8082)

État au 2026-12-16, branche `recette-anomalies-20261216`. **Rapport provisoire : la suite navigateur complète n'a pas été exécutée sur la révision finale** (chargeur débranché). Statuts : voir le rapport front-office (**vérifié** = sur les sources actuelles ; **partiel** = suite complète du 2026-12-15 sur la révision précédente).

## Écrans

| Écran | Route | Rôles qui lisent / agissent | Fonctionnalité | Vérification | Résultat | Preuve | Anomalie ou limite |
|---|---|---|---|---|---|---|---|
| Vue d'ensemble | `/` | admin, catalog_manager, analyst, logistics | indicateurs, graphiques | `admin-overview` 16 | partiel | `navigateur-scenarios.md` (15/12) | — |
| Catalogue | `/catalog` | tous (écriture : admin, catalog_manager) | produits, photos | `admin-products` 7, `admin-product-photo` 6 (boucle 5 × 6/6 le 16/12) | partiel | `suites/photo-boucle-*.log` | échec intermittent de la photo en passe complète, cause inconnue |
| Commandes | `/orders` | admin, analyst, logistics, sales | liste, détail, transitions, annulation | `admin.spec` 23 ; suite `services` (commandes, saga) | partiel | idem | — |
| Stock, entrepôts, exemplaires | `/logistics` | admin, analyst, logistics, catalog_manager (lecture) | niveaux, mouvements, réservations, exemplaires | `admin.spec` ; suites `services` et `repairs` | partiel | `suites/services.log`, `repairs.log` | — |
| Observabilité | `/observability` | admin | santé des services | `admin.spec` | partiel | — | — |
| Alertes | `/alerts` | admin, analyst (lecture), logistics | traitement des incidents | `admin-alerts` 5 ; suite `data` (15 tests du centre d'alertes, passés avant l'interruption) | partiel | `suites/data-interrompue-*.log` | passe `data` complète à rejouer |
| Livraisons (affectation) | `/deliveries` | admin, logistics (écriture), analyst | préparation, affectation, réaffectation | `admin-deliveries` 2 ; suite `services` : 13 tests de livraison, dont 2 nouveaux d'affectations simultanées | **vérifié** (API) / partiel (écran) | `suites/services.log` | — |
| **Espace livreur** | `/courier` | **courier** | mes missions, prise en charge, début, confirmation, incident | `admin-deliveries` ; suite `services` : un livreur ne voit et ne modifie que ses missions | **vérifié** (API) / partiel (écran) | idem | — |
| Réparations | `/repairs` | admin, sales, logistics, analyst | dossiers, correspondance, décision | `admin-repairs` 9 ; suite `repairs` 81 | partiel (écran) / **vérifié** (API) | `suites/repairs.log` | — |
| Approvisionnements | `/procurement` | admin, sales, logistics, analyst (approbation : admin) | plan d'achats, brouillons | `admin.spec`, `admin-assistant` 6 | partiel | — | — |
| Réceptions | `/receipts` | admin, logistics (écriture), analyst | import, contrôle | `admin-receipts` 3 | partiel | — | — |
| Rapports | `/reports` | tous les rôles internes ; chiffre d'affaires : admin, analyst | rapports, hebdomadaire | `admin-reports` 5, `admin-weekly-report` 6 | partiel | — | — |
| Assistant | `/assistant` | tous les rôles internes | questions, navigation, brouillons | `admin-assistant` 6, `admin-assistant-navigation` 8 ; suite assistant 115/116 ; recette réelle 26/26 | partiel | `suites/assistant.log`, `assistants/` | 1 échec d'intégration (plan d'achats), corrigé dans le code, non rejoué ; destinations Alertes et Livraisons ajoutées, image à reconstruire |
| Réglages | `/settings` | tous les rôles internes | préférences | `theme-admin` 5 | partiel | — | — |
| Affichage téléphone | toutes pages | — | tiroir, barre basse | `admin-responsive` 9 | partiel | — | — |

## Espace livreur : où et comment

- Application **back-office** (`http://localhost:8082`), route **`/courier`**, entrée de navigation **« Mes livraisons »**.
- Rôle Keycloak **`courier`** (comptes de démonstration `courier.a`, `courier.b`). Un compte livreur sans autre rôle est **redirigé vers `/courier`** et n'a qu'un écran.
- Actions : voir ses missions, prise en charge, début de livraison, confirmation (jamais plus que la quantité commandée), incident, historique. L'affichage dans le back-office ne donne aucun droit d'administration.
- Preuves (suite `services` sur `5831ea2`, `test_deliveries.py`) : un livreur ne voit et ne modifie que ses missions ; affectation par le personnel habilité, réaffectation tracée ; transitions hors ordre refusées ; six affectations simultanées : un seul livreur, un seul événement d'affectation ; livreur de capacité 1 : jamais dépassée.
- L'application native du livreur n'a pas été exécutée.

## Alertes : qui calcule, qui traite

Voir le bilan technique (section Alertes).
