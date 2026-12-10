# ADR-035 — Rapport hebdomadaire du chiffre d'affaires (Airflow, Spark, révisions, exports)

Statut : acceptée, 2026-12-10. **Réalisé et vérifié** sur la pile réelle (DAG Airflow, job Spark, PostgreSQL, API, écran, serveur de capture d'e-mails). Aucun envoi vers un vrai serveur d'e-mails n'a été exécuté.

## Contexte
Il fallait un rapport officiel, reproductible et sans doublon silencieux, qui orchestre un **vrai calcul Spark batch**, publie ses tables, produit des exports, notifie l'équipe et se relance sans produire deux fois le même e-mail. Aucun total financier ne vient d'un modèle de langage.

## Période : semaine civile Europe/Paris, déclenchement distinct
- Période analysée : **lundi 00:00 inclus au lundi suivant 00:00 exclu, heure de Paris**. Une semaine dure 167 h (fin mars), 168 h ou 169 h (fin octobre) ; le changement d'heure tombe toujours un dimanche, donc le lundi 00:00 est sans ambiguïté.
- Planification : **lundi à 08:00 heure de Paris** (`0 8 * * 1`, fuseau du DAG Europe/Paris, `catchup=False`, une exécution à la fois).
- **Comportement vérifié d'Airflow 2.10.5** : une exécution planifiée est rattachée à l'intervalle [déclenchement précédent, déclenchement], donc de lundi 08:00 à lundi 08:00 : ce n'est **pas** une semaine civile. La période est donc recalculée à partir de l'instant de déclenchement (`periods.last_completed_week`), jamais de l'intervalle d'Airflow. Une exécution **manuelle** est rattachée par Airflow au dernier créneau planifié ; son instant utile est la date logique (maintenant), ou la semaine demandée.
- Preuves : 15 tests de périodes (changements d'heure de mars et d'octobre, dimanche 23:59, lundi 00:00 pile, suites de semaines sans trou ni recouvrement) ; test réel du calendrier Airflow (lundi 30 mars 08:00 = 06:00 UTC, lundi 26 octobre 08:00 = 07:00 UTC) ; règle de l'API identique à celle du DAG sur quatre ans.

## Définitions financières (écrites avant de calculer)
| Notion | Règle |
|---|---|
| Montants | centimes, **tels qu'enregistrés dans les événements** (jamais le prix courant du catalogue) |
| CA payé brut | paiements `payment.succeeded` dont la date de **confirmation** tombe dans la semaine (Paris) |
| Remboursements | `payment.refunded` rattachés à **leur propre date** de confirmation |
| Encaissements nets | brut − remboursements (contrainte en base) |
| Ventes de la semaine | commandes **créées** dans la semaine et **payées à la date du calcul** ; diffèrent des encaissements nets (commandes payées plus tard, paiements de commandes plus anciennes, remboursements) |
| Panier moyen | brut ÷ commandes payées ; **absent** (null) s'il n'y en a aucune, jamais une division par zéro |
| HT / TTC, livraison | **le modèle de commande ne contient ni taxe ni frais de livraison** : HT/TTC n'est pas distinguable et n'est pas inventé |
| Devise | lue dans l'événement ; une devise autre que la principale est listée à part, **jamais additionnée** |
| Exclus (et comptés) | tentatives refusées, doublons de paiement et de remboursement, événements **synthétiques** de recette |
| Nature des montants | tous les paiements sont **simulés** ou en mode test : le rapport le dit en toutes lettres |

Découverte importante (mesurée) : **le numéro de commande n'est pas unique dans le temps** en développement. Chaque remise à zéro de la base rejoue les mêmes numéros : 475 des 1 119 numéros de commande réels apparaissent plusieurs fois entre le 6 novembre et le 10 décembre. Un rattachement par numéro seul mélangeait des commandes différentes (140 faux « montants différents », ventes sous-évaluées de 85 %). Chaque paiement est donc rattaché à la création de commande **la plus récente portant le même numéro avant lui** (jointure datée). La première révision publiée de la semaine du 23 novembre portait ce défaut ; la relance a produit la révision 2 corrigée, avec e-mail de correction.

## Architecture
```
 lundi 08:00 (Paris) ─► DAG reloop_weekly_revenue_report ─► résoudre la période ─► job Spark (curated, version Delta figée) ─► contrôles ─► exports PDF/CSV/XLSX relus ─► notification
        ▲                                                                                       │                              │
        │ relance autorisée : API (administration) ─► table weekly_report_requests ─► DAG de relève (chaque minute)            ▼
        └───────────────────────────────────────────────────────────────────────────────────  PostgreSQL analytics.weekly_revenue_reports (révisions) + Delta consumption/weekly_revenue
```
- **Calcul** : spark-submit (local[2]) lancé par la tâche Airflow ; lit `curated` à une **version Delta figée** (enregistrée dans le rapport : reproductible) ; agrège la semaine et la semaine précédente.
- **Publication** : PostgreSQL (servie par l'API) et tables Delta `consumption/weekly_revenue` et `weekly_revenue_daily` (une ligne par révision, historique conservé).
- **Pas d'API Airflow exposée** : l'interface d'Airflow est locale et sans authentification ; l'autorisation (administration) est contrôlée par l'API, qui enregistre une **demande** ; un second DAG la relève chaque minute et la transmet. Une seule demande en cours par semaine (index unique).
- **Exports** : CSV (format long), XLSX (sept feuilles, montants en centimes et en euros), PDF (synthèse, comparaison, graphique, qualité, conventions). Chaque export est **relu avant publication** (PDF rendu et texte vérifié, XLSX rouvert, CSV réanalysé) ; SHA-256 enregistré et exposé.
- **Lien rapport ↔ exécution** : `run_id`, version de `curated`, version de calcul, empreinte, fraîcheur des données (dernier événement ingéré).

## Idempotence, révisions, notifications
- Verrou par semaine (verrou consultatif PostgreSQL). **Mêmes chiffres** (même empreinte) : aucune révision, aucun e-mail, seule la date de dernière vérification change. **Chiffres différents** (correction tardive, règle corrigée) : la révision courante passe à `SUPERSEDED`, une révision N+1 est créée avec l'écart champ par champ, et l'e-mail dit explicitement « correction » et « remplace la révision N ».
- L'empreinte exclut ce qui varie à chaque exécution sans que les données changent (date du calcul, exécution, état du moment des alertes, comparaison).
- **Une notification au plus par révision et par destinataire** (contrainte unique) ; un échec est enregistré (`FAILED`) et retenté, un envoi réussi n'est jamais réécrit. La décision d'envoyer vient de **l'état en base**, pas de la valeur transmise entre tâches : un test a montré qu'une reprise pouvait sinon faire sauter la notification d'une nouvelle révision.
- Destinataires : variable d'environnement et/ou variable Airflow `reloop_report_recipients`, **aucune valeur par défaut**, aucune adresse inventée. Transport « capture » (Mailpit) par défaut ; transport réel seulement avec un serveur configuré, et il **refuse** les adresses de démonstration (`@reloop.example`).

## API, droits, écran
- `GET /v1/reports/weekly-revenue` (+ `/{id}`, `/{id}/files/{pdf|csv|xlsx}`, `/requests`), `POST /v1/reports/weekly-revenue/requests`.
- Lecture et téléchargement : **administration et analyse** ; relance : **administration** ; les autres rôles reçoivent 403. Adresses et états d'envoi : administration seulement. Une semaine non terminée est refusée (422) : jamais un montant provisoire présenté comme définitif.
- Écran « Rapports », onglet « Chiffre d'affaires hebdomadaire » : historique (révisions courantes ou toutes), consultation, comparaison, jours, qualité, pilotage, conventions, téléchargement (web ; message honnête sur mobile natif), relance et suivi de la demande.

## Contenu du rapport
Période, fuseau, révision, version de calcul, fraîcheur ; brut, remboursements, net, ventes ; commandes payées et créées, panier moyen ; comparaison à la semaine précédente (variation indéfinie quand le dénominateur est nul) ; ventilation par jour et par moyen de paiement ; qualité (doublons, tardifs, quarantaine, synthétiques exclus, anomalies de rapprochement) ; pilotage (réparations, références passées sous le seuil de stock, alertes actives).

## Résultats mesurés
- Calcul Spark réel lancé par Airflow : environ 60 à 70 s pour deux semaines de données (mesures sur la pile locale, machine de développement) ; exécution complète d'une demande, relève comprise : 2 à 3 minutes.
- **Recalcul indépendant** (Python pur, mêmes événements `curated`, même version) = rapport publié, pour les semaines du 16 novembre (brut 22 166,66 €, 286 commandes payées) et du 23 novembre (brut 23 808,64 €, 320 commandes payées) : montants, jours, anomalies, doublons, tardifs et synthétiques exclus.
- Relance de la même semaine : aucune nouvelle révision, aucun e-mail ; six demandes simultanées : une seule créée ; publication concurrente de six exécutions : une création, cinq « inchangé ».

## Limites (honnêteté)
- Les montants sont **simulés ou en mode test** : aucun encaissement réel n'existe.
- **Pas de ventilation par secteur ou catégorie** : les événements ne portent pas la catégorie du produit (elle est dans MongoDB, hors périmètre du pipeline).
- **Pas d'indicateur de livraison** : aucun événement de livraison n'est publié sur Kafka.
- Les commandes créées par les tests d'intégration via la vraie API n'ont **aucun marqueur de test** dans le flux d'événements : elles sont comptées comme réelles (seuls les événements du générateur de données sont exclus comme synthétiques).
- 48 paiements de la semaine du 23 novembre n'ont aucune création de commande antérieure dans `curated` : ils sont comptés et déclarés en anomalie, non écartés.
- Le recalcul indépendant valide les règles de calcul ; la déduplication et la validation des événements bruts de `curated` sont couvertes par les tests du pipeline.
- Transport e-mail réel non exécuté ; exports stockés en base (quelques dizaines de ko chacun) : au-delà de plusieurs milliers de rapports il faudrait un stockage objet.
- Airflow tourne en mode local (LocalExecutor) sans authentification, port local seulement : pas de production.
