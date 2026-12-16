# Bilan technique : anomalies, assistants, alertes, e-mails, paiements, suites

État au 2026-12-16. Branche `recette-anomalies-20261216`, non poussée. **Bilan provisoire.** Trois niveaux de preuve à ne pas confondre :

| Niveau | Ce qui est concerné |
|---|---|
| Tests **unitaires** des modifications commitées avec ce bilan | garde-fou de langue renforcé, mode du plan d'achats : 415 réussis (fournisseur et passerelle simulés) |
| Tests exécutés avec **l'ancienne image** de l'assistant (`e7592d144c76`, sans ces modifications) | intégration assistant 115/116, recette réelle 26 scénarios |
| Validations **encore manquantes** | image reconstruite, intégration et recette des assistants, tests de dépréciation, passe `data` complète, suite navigateur complète |

## 1. CI du commit publié `13911293d755ec23afc29c1ee31a3bbdfc22079c`

Exécution `ci` n° 7, événement push, **réussie** : https://github.com/amlmbr/reloop-market/actions/runs/49676119972

| Job | État | Conclusion | Raison d'un statut ignoré |
|---|---|---|---|
| statique, unitaires, contrats | terminé | réussi | — |
| construction des images | terminé | réussi | — |
| temps réel (Kafka, Spark, Delta) | terminé | **ignoré** | déclenchement manuel seulement (`workflow_dispatch`) |
| intégration et bout en bout (Compose réel) | terminé | **ignoré** | déclenchement manuel seulement |

Aucun job manuel n'a été lancé. Un job ignoré n'est pas un job réussi.

## 2. Anomalies

### A. 503 repairs-service → stock-service : **atténué, anomalie ouverte**
- **Symptôme** : 503 « inventaire injoignable ou trop lent (plus de 2 s) » au premier appel après un redémarrage de stock-service.
- **Reproduction** : le 503 lui-même **n'a pas été reproduit**. La latence qui le rend possible l'a été (`anomalies/repro-*.log`, `mesure-*.log`).
- **Causes mesurées** : (1) reconnexion du canal gRPC côté client après redémarrage (premier appel 0,72 à 1,78 s contre 0,25 s) ; (2) démarrage à froid de stock-service : premier appel vu par stock 0,2 s à vide, **1,06 à 1,27 s sous charge** du processeur, contre 0,02 à 0,04 s ensuite.
- **Correction** : repairs-service et catalog-service gardent leur canal joint en arrière-plan ; stock-service préchauffe JPA et les clés JWKS avant de se déclarer prêt. Aucune échéance ni nouvel essai modifié.
- **Après correction** : 0,39 à 0,64 s à vide (stock : 0,05 à 0,07 s) ; sous charge, côté stock 0,24 à 0,30 s ; stock arrêté : 503 explicite à 2,2 s, jamais un stock nul ; au retour : 0,5 à 0,75 s.
- Scénarios sans échec : à froid, redémarrage, arrêt court, arrêt brutal, inactivité 330 s et 900 s.

### B. Photo de produit : **ouverte, cause inconnue**
- Échec une fois en passe complète (15/12), jamais en relance ciblée (6/6 le 15/12, 5 × 6/6 le 16/12).
- Ajout : à tout échec, le scénario joint le trafic `/v1/catalog`, les images de la page et le texte visible. L'assertion est inchangée.
- La passe navigateur complète qui devait l'observer n'a pas été lancée.

## 3. Assistants

**Instructions** : `Backend/services/assistant-service/app/prompts/` (règles communes, profil interne, profil client, manifeste, journal). Assemblage : profil + règles communes ; la consigne de langue est ajoutée à chaque requête. Détail et limites : `README.md` du service.

**Règle de langue** (code) : demande explicite, puis langue du message, puis contexte, puis interface, puis français. Preuves : `tests/unit/test_language_and_prompts.py` et la recette réelle.

**Garde-fou** : si la réponse du modèle est dans l'autre langue, une seule réécriture, **sans outil** (aucune action métier), avec la même classe de données que la conversation. Elle n'est retenue que si nombres, identifiants, références, statuts, liens, sources, négations et conditions sont conservés. **Si la réécriture est impossible ou échoue à un contrôle**, la réponse d'origine est conservée et la limite le dit, dans la langue demandée. Ces contrôles comparent la forme, pas le sens.

**Fournisseur réellement exécuté** : modèle local `llama3.2` par Ollama. Azure et les autres fournisseurs : **non configurés, non exécutés**. Les tests unitaires utilisent un fournisseur simulé.

**Recette réelle** (`scripts/recette_assistants.py`), deux passes **avec des codes différents**, à ne pas lire comme de la variabilité :

| Passe | Résultat | Fichier |
|---|---|---|
| 1 (commit `5831ea2` moins les correctifs suivants) | 23 vérifiés, 2 partiels, 1 en échec | `assistants/recette-assistants-1-avant-garde-fou.md` |
| 2 | 26 vérifiés | `assistants/recette-assistants.md` |

Changements entre les deux : garde-fou de langue (première version) ; destinations Alertes et Livraisons ; reconnaissance de l'anglais pour la navigation du personnel ; aide en anglais confiée au modèle. Depuis la passe 2, le garde-fou a été renforcé et la règle du plan d'achats ajoutée : **la recette n'a pas été rejouée avec ce dernier code**. Elle ne garantit pas la qualité des réponses du modèle.

**Suite d'intégration assistant** (16/12, image de la passe 2) : **115 réussis, 1 échec** (`test_a_budget_question_uses_the_multi_plan_by_default` : le modèle a envoyé `parts="single"`). Corrigé par le code (`business_defaults`), couvert par des tests unitaires, **non rejoué sur la pile**. Il n'est pas établi si les nouvelles instructions ont favorisé ce choix.

**Règle du plan d'achats** (`get_purchase_plan`, `prepare_purchase_proposal`) : « multi » sans précision ; « single » seulement si la personne le demande (il est alors envoyé même si le modèle l'omet), la demande la plus récente de la conversation l'emporte, les droits de l'outil ne changent pas. Une formulation non reconnue donne « multi ». L'API HTTP `/v1/assistant/proposals` garde son défaut historique « single » quand le champ est omis : **non modifiée**, à décider.

## 4. Alertes

| Règle | Moteur propriétaire | Exposée par | Lecture | Traitement | E-mail |
|---|---|---|---|---|---|
| `LOW_STOCK` (stock bas) | Flink | insights-service | admin, analyst, logistics | admin, logistics | équipes abonnées |
| `WAREHOUSE_SATURATION` | Spark | insights-service | admin, analyst, logistics | admin, logistics | équipes abonnées |
| `CART_ABANDONED` | Spark | insights-service | admin, analyst | admin | équipes abonnées |
| `ORDER_SPIKE` | Spark | insights-service | admin, analyst | admin | équipes abonnées |
| `PAYMENT_FAILURE` | Spark | insights-service | admin, analyst (pas logistics) | admin | équipes abonnées |

Lecture et traitement sont relus dans `insights-service/app/services/alert_rules.py` (`HANDLERS` ; l'analyse lit tout, en lecture seule). Le droit de traiter est renvoyé par l'API pour chaque incident (`can_handle`) ; la fermeture manuelle d'une condition encore active est réservée à l'administration ; les ventes n'ont pas accès au centre d'alertes, même si l'équipe ventes est responsable de la règle « panier abandonné » ; **le client ne voit aucune alerte**.

**Cycle vérifié** : déclenchement, affichage, acquittement et affectation, résolution, nouvelle occurrence, doublons, rejeu, reprise, séparation entre condition active et traitement humain (`test_alert_center.py`, 15 tests). Ils sont passés le 16/12 avant l'interruption de la suite `data` (**pas une passe complète**) et dans la passe complète du 15/12 (116 réussis, révision précédente).

## 5. E-mails

| Type | Déclencheur | Émetteur | Destinataires | Où le lire |
|---|---|---|---|---|
| Alerte métier | ouverture, rappel, changement de sévérité, acquittement, résolution | `notification-worker` (insights-service) | abonnements par équipe, gérés par l'administration | Mailpit |
| Alerte technique | règle Grafana (service arrêté, tâche en échec…) | Grafana | `plateforme@reloop.example`, `donnees@reloop.example` | Mailpit |
| Rapport hebdomadaire | DAG Airflow : nouveau rapport ou correction | Airflow (`reloop_reporting/notify.py`) | variable `REPORT_RECIPIENTS` / `reloop_report_recipients`, aucune valeur par défaut | Mailpit |

**Destination testée** : serveur de capture **Mailpit** (`http://127.0.0.1:18025`). Rien ne sort de la plateforme. Aucune livraison SMTP externe n'est prouvée ni tentée. Retries, absence de doublon et panne SMTP sont couverts par `test_alert_center` et `test_weekly_report*`. Aucun e-mail n'est envoyé aux clients.

## 6. Paiements

- **Fournisseur par défaut : simulé** (payment-service). Aucune donnée de carte dans le schéma (`test_no_card_data_exists_in_the_schema`). Au-delà d'un plafond : refus motivé.
- **Stripe en mode test** : optionnel (`RELOOP_PAYMENT_PROVIDER=stripe`, page de paiement hébergée, retour `/payment/return`, notifications signées). **Jamais le vrai Stripe** : seuls un faux serveur local et des clés factices existent ; non exécuté ici.
- **Vérifié par la suite `services` (16/12, `5831ea2`)** : paiement accepté, refus, double envoi et rejeu idempotent, paiements simultanés (un seul débit), résultat inconnu puis réconciliation, réponse perdue sans doublon, annulation avec remboursement unique et libération du stock.
- **Ignorés** : 10 tests de `test_stripe_flow.py`, raison exacte « faux serveur Stripe absent (profil stripe-stub) » ; 2 scénarios navigateur `customer-stripe`, condition « `RELOOP_E2E_STRIPE` non défini (paiement simulé par défaut) ».
- Aucun paiement réel.

## 7. Suites

| Suite | Révision | Résultat | Remarque |
|---|---|---|---|
| db | `5831ea2` | 151 réussis | passe complète |
| auth | `5831ea2` | 77 réussis | passe complète |
| services | `5831ea2` | 521 réussis, 10 ignorés, **3 erreurs** | erreurs : port 18099 refusé par Windows (environnement) |
| repairs | `5831ea2` | 81 réussis | passe complète |
| dépréciation (ciblée) | `5831ea2` | **5 erreurs** | `Code not valid` à la connexion après redémarrage ; cause non établie ; les 3 erreurs de `services` ne sont donc pas levées |
| assistant | `5831ea2` (images) | **115 réussis, 1 échec** | voir §3 |
| data | `5831ea2` | **interrompue** (101 réussis, 1 échec) | redémarrage Windows Update ; l'échec de décodage vient de mon lancement (`PYTHONIOENCODING`), à confirmer par un rejeu |
| data (relance) | — | **non lancée** | batterie à 31 950 mWh sans chargeur |
| navigateur complet | — | **non lancée** | idem |
| navigateur ciblé | `5831ea2` | `customer-dashboard` 6/6 ; photo 5 × 6/6 | ciblé, pas une passe complète |
| unitaires assistant | code commité avec ce bilan | 415 réussis | simulés, pas sur la pile |
| unitaires repairs / catalog | `cad51fc` | 109 / 84 réussis | |
| JUnit Java | `cad51fc` | réussis (hook 14/14) | |

## 8. Images exécutées

stock `409c04d2836a`, repairs `1b8ea774e7b5`, catalog `22b7902b10e5`, assistant `e7592d144c76` (construites à partir des commits jusqu'à `dc87ae4`) ; orders et payment : images JPA de `4416498`. **L'image de l'assistant ne contient ni le garde-fou renforcé ni la règle du plan d'achats.**

## 9. Limites et travail restant

1. Reconstruire l'image de l'assistant depuis le commit, vérifier la révision embarquée, puis rejouer son intégration et sa recette.
2. Diagnostiquer les tests de dépréciation (les 3 erreurs de `services` ne sont pas levées).
3. Passe `data` complète puis suite navigateur complète, une à la fois.
4. Copie de publication non mise à jour ; rien n'est poussé.
5. Anomalies ouvertes : 503 (atténué), photo produit, erreurs de connexion du test de dépréciation après redémarrage.
6. Natif non exécuté. Pas de comparaison de performance au-delà des mesures du §2.
