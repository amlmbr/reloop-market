# Fiches de définition des indicateurs — rapports existants (2026-12-18)

Lecture : **source** = d'où vient la donnée ; **propriétaire** = qui calcule ; **grain** = unité de l'agrégat ; **bornes** = intervalle de temps (inclus/exclu) ; **fraîcheur** = âge maximal de la donnée ; **complétude** = ce qui peut manquer. Tous les montants sont des **centimes d'euro** tels qu'enregistrés dans les événements (aucune conversion de devise, aucune taxe ni frais de livraison : le modèle de commande n'en porte pas). Tous les paiements du jeu de données sont **simulés ou en mode test**.

## A. Rapport financier hebdomadaire (Airflow + Spark) — `docs/adr/ADR-035`, `reloop_reporting/definitions.py`

| Indicateur | Formule | Source et propriétaire | Statuts / événements retenus | Remboursements, annulations | Temps retenu | Bornes (Europe/Paris) |
|---|---|---|---|---|---|---|
| CA payé brut (`gross_paid_cents`) | somme des paiements confirmés | événements `payment.succeeded` ; job Spark | paiements confirmés uniquement ; refusés, doublons, événements de recette exclus et **comptés** | n'est pas diminué ici | **date de confirmation du paiement** | lundi 00:00 **inclus** → lundi suivant 00:00 **exclu** |
| Remboursements (`refunds_cents`) | somme des remboursements confirmés | `payment.refunded` | confirmés | rattachés à **leur propre date**, pas à celle du paiement d'origine | date de confirmation du remboursement | idem |
| Encaissements nets (`net_cash_cents`) | brut − remboursements | calculé | — | oui | — | idem |
| Ventes de la semaine (`sales_cents`) | somme des `total_cents` des commandes **créées** dans la semaine et **payées à la date du calcul** | `order.created` + paiements rattachés | commandes payées (rattachement durable par corrélation, règle de date en secours) | un paiement remboursé reste « payé » | date de **création** de la commande | idem |
| Commandes payées (`paid_orders`) | commandes distinctes ayant un paiement confirmé dans la semaine | idem | — | — | date du paiement | idem |
| Commandes créées / tentatives refusées | comptes | `order.created`, `payment.declined` | — | — | date de l'événement | idem |
| Panier moyen | ventes ÷ commandes payées ; `null` sans commande payée | calculé | — | — | — | idem |

- **Fraîcheur** : version `curated` **figée** (`versionAsOf`) ; `data_fresh_until` = plus grand `ingested_at` de cette version (**ne prouve pas** que tout est arrivé : la complétude par partition vient avec `curated_progress`).
- **Complétude** : la table de quarantaine lue en erreur ne vaut **plus** « zéro rejet » (correction du chantier 4) ; une source tronquée est déclarée partielle, jamais zéro.
- **Propriétaire** : équipe données (job `weekly_revenue_job.py`) ; consommateurs : insights-service (lecture), back-office (rôles admin, analyst).

## B. Rapports de l'assistant (`assistant-service`, `reporting.py`)

| Indicateur | Formule | Source | Statuts retenus | Remboursements, annulations | Temps retenu | Bornes |
|---|---|---|---|---|---|---|
| Chiffre d'affaires | somme des `total_cents` des commandes de la période aux statuts **PAID, PREPARING, SHIPPED, DELIVERED** | `GET /v1/orders` avec les droits de l'appelant | ces quatre statuts | une commande annulée (CANCELLED) n'est pas comptée ; **aucun remboursement n'est déduit** | date de **création** de la commande | `daily` : la veille civile ; `weekly` interactif : 7 jours civils complets ; `weekly` automatique : **semaine ISO précédente** ; `on_demand` : période nommée ou bornes (92 jours au plus) — toujours `[début, fin[` |
| Panier moyen | CA ÷ commandes payées ; `null` sans commande payée | idem | idem | idem | idem | idem |
| Commandes par statut, paiements refusés | comptes | idem | tous | — | idem | idem |
| Réparations (dossiers, bloqués) | comptes ; bloqué = `NO_MATCH` ou `SUBMITTED`/`MATCHED` depuis 3 jours ou plus | `GET /v1/repairs` | — | — | état **courant** (pas la période) | état à la date de génération |
| Stock sous le seuil | lignes dont disponible ≤ seuil ; quantité suggérée = seuil × 2 − disponible (une **proposition**) | `GET /v1/inventory` | — | — | état **courant** | état à la date de génération |

- **Droits** : chaque section est lue avec le jeton de l'appelant ; un droit absent ou un service en erreur donne une section **« indisponible »**, jamais un zéro. Une lecture tronquée (plus de 20 pages) est déclarée `truncated`.
- **Complétude** : le rapport porte `complete = false` si une section est indisponible ou tronquée.

## C. Rapprochement sur un même jeu fictif (`Backend/data/airflow/tests/test_report_reconciliation.py`, exécuté : 3 réussis)

Semaine W du lundi 7 au dimanche 13 décembre 2026 ; calcul le 15 décembre. Cinq commandes fictives : O1 (créée la veille de W, payée le lundi 00:10, 100,00 €), O2 (50,00 €, payée), O3 (80,00 €, paiement refusé), O4 (60,00 €, payée puis remboursée et annulée), O5 (créée le dimanche 22:00, payée le lundi suivant, 40,00 €).

| Chiffre | Financier (A) | Assistant (B) |
|---|---|---|
| Brut / revenu | 210,00 € | 90,00 € (O2 + O5) |
| Remboursements | 60,00 € | non déduits |
| Net | **150,00 €** | — |
| Ventes (créées dans W et payées) | 150,00 € | 90,00 € |
| Commandes payées | 3 | 2 |

Écarts expliqués, rien n'est forcé : **net A = revenu B + O1 − O5** (150 = 90 + 100 − 40) ; **ventes A = revenu B + O4** (150 = 90 + 60 : O4 est créée et payée dans W, B l'exclut parce qu'elle est annulée). Les deux chiffres répondent à deux questions différentes (« combien a-t-on encaissé cette semaine ? » et « combien de commandes payées ont été passées cette semaine ? »).

## D. Rapport « logistique » : ce qui existe et ce qui manque

- **Présent** (dans B et dans le pilotage de A) : stock sous le seuil (état courant), dossiers de réparation par statut et bloqués, alertes de stock bas levées dans la semaine (A).
- **Explicitement indisponible** : les **livraisons** — « aucun événement de livraison publié sur Kafka : indicateur indisponible » (A, `pilotage.deliveries`). Les compteurs d'états de livraison du back-office lisent la base d'orders, mais ne sont pas un rapport exporté.
- **Absent, à proposer séparément** (non implémenté, aucun calendrier ni destinataire activé) : réservations (créées, expirées, libérées), mouvements et **rotation du stock**, expéditions préparées / livrées / en retard (délais de bout en bout), tentatives et incidents de livraison, retours, répartition par livreur. Les agrégats quotidiens existants ne prouvent **pas** l'existence d'un rapport quotidien exporté.
- **Extension jour / semaine / mois** : le mensuel financier existe (somme des jours des rapports hebdomadaires, couverture dite). Le moteur actuel (`aggregate` par période) peut recevoir un autre `ReportPeriod` ; **aucun nouveau calendrier ni destinataire n'est activé** sans demande métier.
