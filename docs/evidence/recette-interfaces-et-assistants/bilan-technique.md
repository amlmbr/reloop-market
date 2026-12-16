# Bilan technique : anomalies, assistants, alertes, e-mails, paiements, suites

État au 2026-12-16. Branche `recette-anomalies-20261216`, non poussée. Commit des corrections : `1aa17c2`.

**À lire avant les chiffres.** Aucune passe complète de toutes les suites n'a été rejouée sur `1aa17c2`. Après la dernière correction, seuls les tests touchés ont été relancés (catalogue et assistant). Un test d'isolation a échoué une fois (§7).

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

### A. 503 repairs-service → stock-service : **atténué, ouverte**
- **Symptôme** : 503 « inventaire injoignable ou trop lent (plus de 2 s) » au premier appel après un redémarrage de stock-service.
- **Reproduction** : le 503 lui-même **n'a pas été reproduit**. La latence qui le rend possible l'a été (`anomalies/repro-*.log`, `mesure-*.log`).
- **Causes mesurées** : reconnexion du canal gRPC côté client (premier appel 0,72 à 1,78 s contre 0,25 s) ; démarrage à froid de stock-service (premier appel 1,06 à 1,27 s sous charge, contre 0,02 à 0,04 s ensuite).
- **Correction** : canal gardé joint en arrière-plan ; préchauffage de stock-service. Aucune échéance ni nouvel essai modifié.
- **Après correction** : 0,39 à 0,64 s à vide ; stock arrêté : 503 explicite à 2,2 s, jamais un stock nul ; au retour : 0,5 à 0,75 s.

### B. Photo de produit (échec intermittent) : **cause prouvée, corrigée**
- **Symptôme** : la boutique n'affichait pas la photo d'un produit qui venait d'être créé.
- **Preuve** (trace de la passe complète) : la recherche de la référence exacte a renvoyé **76 produits** ; l'index texte la découpe en mots et retient tout produit en partageant un. Triée par nom, la pièce cherchée n'était pas sur la première page.
- **Second défaut** : le test attendait la première image venue ; il réussissait dès qu'un autre produit avec photo figurait sur la page, d'où l'intermittence.
- **Correction** : une saisie correspondant à une référence ne renvoie que les références ; une saisie en `RL-` ne retombe jamais sur la recherche par mots. Le test attend l'image **de la référence créée** (assertion plus stricte).
- **Après correction** : `admin-product-photo` 6/6 à deux reprises ; test d'intégration dédié réussi. L'API HTTP et les contrats sont inchangés.

### C. Alerte « panier abandonné » absente de la liste : **cause prouvée, test corrigé**
- Spark a fermé l'alerte de test à 13:31:54.7 (`alerts_resolved: 1`) ; le test l'a cherchée à 13:31:57.4. L'alerte injectée n'avait aucun panier réel : le moteur avait raison.
- Le test lève maintenant l'alerte juste après un passage du moteur (témoin), avec un délai de test porté à 150 s. Aucune assertion modifiée. Relance : `admin-alerts` 5/5.

## 3. Assistants

**Instructions** : `Backend/services/assistant-service/app/prompts/` (règles communes, profils interne et client, manifeste, journal), version `2026-12-16.1`. **Règle de langue** (code) : demande explicite, puis langue du message, contexte, interface, français. **Garde-fou** : une seule réécriture sans outil, rejetée si nombres, références, statuts, liens, sources, négations ou conditions changent ; alors la réponse d'origine est conservée et la limite le dit.

**Fournisseur réellement exécuté** : modèle local `llama3.2` par Ollama ; embeddings `bge-m3` locaux. **Azure : le service l'annonce `NOT_CONFIGURED`** (« `FOUNDRY_AUTH=entra` mais le paquet `azure-identity` n'est pas installé ») ; il n'a pas été exécuté. Les variables `FOUNDRY_*` de ce poste contiennent pourtant des valeurs factices : `scripts/setup.py` génère une valeur aléatoire pour toute variable vide de `.env.example` (antérieur à ce chantier, non corrigé ; avec ce paquet ou `api_key`, elles passeraient le contrôle de configuration).

**Réponses composées par le code** (nouveau) :
- question de procédure dans une autre langue que le français : recherche dans les documents autorisés au rôle, passage présenté avec sa source ;
- « comment fonctionne ReLoop ? » : sections du guide public et mention du paiement simulé, en français ou en anglais ;
- édition anglaise du corpus (`corpus/en/`) : mêmes identifiants, versions, sections, nombres et droits que le français (vérifié par test). C'est ma traduction, **non relue par une personne**.

### Recette avec le vrai modèle : contrôles automatiques et qualité du contenu

| Passe | Code | Ce que les contrôles vérifiaient | Résultat automatique | Lecture du contenu |
|---|---|---|---|---|
| 1 | avant le garde-fou de langue | langue, droits, actions, sources | 23 / 2 partiels / 1 échec | — |
| 2 | image `e7592d144c76` | idem | 26 vérifiés | non lue en détail |
| 3 | `01fa2db` | idem | 26 vérifiés | **2 réponses anglaises sans contenu utile** |
| 4 | assistant de `1aa17c2` | idem **plus les éléments attendus** pour les procédures et le guide | 25 vérifiés, 1 partiel | voir ci-dessous |

Fichiers : `assistants/` (passes 1 et 2), `assistants/image-01fa2db/`, `assistants/image-correctifs/`. Les changements de code entre passes expliquent les écarts : ce n'est pas de la variabilité.

Qualité à la lecture, passe 4 :
- **Correct** : procédure en anglais (étapes et `PROC-QC-001`) ; « How does ReLoop work? » (fonctionnalités, limites, sources).
- **Partiel** : « Que faire après un contrôle non conforme ? » **en français** : le passage de la procédure est montré, mais précédé de « je ne trouve pas cette information » (modèle de rédaction fine-tuné). Présent depuis la passe 3 au moins, **non corrigé**.
- **Défaut de formulation** : « Ouvre la liste des alertes » cite `route_id` et `alerts` à la personne.
- Les autres réponses libres du modèle ne sont contrôlées que sur la forme.

**Suites assistant** : 415 puis **428** tests unitaires ; intégration sur la pile 116/116 (`01fa2db`), puis **120/120** (corrections, avec 4 tests de contenu).

**Règle du plan d'achats** : « multi » sans précision ; « single » seulement si la personne le demande, droits inchangés. L'API `/v1/assistant/proposals` garde son défaut historique « single » quand le champ est omis : **non modifiée**, à décider.

## 4. Alertes

| Règle | Moteur | Lecture | Traitement | E-mail |
|---|---|---|---|---|
| `LOW_STOCK` | Flink | admin, analyst, logistics | admin, logistics | équipes abonnées |
| `WAREHOUSE_SATURATION` | Spark | admin, analyst, logistics | admin, logistics | équipes abonnées |
| `CART_ABANDONED` | Spark | admin, analyst | admin | équipes abonnées |
| `ORDER_SPIKE` | Spark | admin, analyst | admin | équipes abonnées |
| `PAYMENT_FAILURE` | Spark | admin, analyst | admin | équipes abonnées |

Toutes exposées par insights-service (`alert_rules.py`). La fermeture manuelle d'une condition active est réservée à l'administration ; les ventes n'ont pas accès au centre d'alertes ; **le client ne voit aucune alerte**.

**Cycle vérifié** (suite `data` complète du 16/12) : déclenchement, acquittement, affectation, résolution, nouvelle occurrence, doublons, rejeu, reprise, condition distincte du traitement ; affichage : `admin-alerts`.

## 5. E-mails

| Type | Déclencheur | Émetteur | Destinataires | Où le lire |
|---|---|---|---|---|
| Alerte métier | ouverture, rappel, sévérité, acquittement, résolution | `notification-worker` | abonnements par équipe | Mailpit |
| Alerte technique | règle Grafana | Grafana | `plateforme@reloop.example`, `donnees@reloop.example` | Mailpit |
| Rapport hebdomadaire | DAG Airflow : nouveau rapport ou correction | Airflow | `REPORT_RECIPIENTS`, aucune valeur par défaut | Mailpit |

**Destination testée : capture Mailpit** (`http://127.0.0.1:18025`). Aucune livraison externe n'est prouvée ni tentée. Aucun e-mail aux clients.

## 6. Paiements

- **Fournisseur par défaut : simulé.** Aucune donnée de carte dans le schéma. Refus motivé au-delà d'un plafond.
- **Stripe test** : optionnel, **non exécuté** (ni le vrai Stripe, ni le faux serveur local).
- **Vérifié par la suite `services`** (16/12, `5831ea2`) : acceptation, refus, rejeu idempotent, paiements simultanés (un seul débit), résultat inconnu puis réconciliation, réponse perdue sans doublon, annulation avec remboursement unique et libération du stock.
- **Ignorés** : 10 tests `test_stripe_flow.py` (« faux serveur Stripe absent (profil stripe-stub) ») ; 2 scénarios `customer-stripe` (`RELOOP_E2E_STRIPE` non défini).
- Aucun paiement réel.

## 7. Suites exécutées

| Suite | Révision | Résultat | Remarque |
|---|---|---|---|
| db | `5831ea2` | 151 réussis | complète |
| auth | `5831ea2` | 77 réussis | complète |
| services | `5831ea2` | 521 réussis, 10 ignorés, 3 erreurs | port 18099 réservé par Windows ; catalogue modifié depuis |
| repairs | `5831ea2` | 81 réussis | complète |
| dépréciation (ciblée) | `5831ea2` | 5 erreurs | veille du PC pendant la connexion (journal Windows) |
| dépréciation (ciblée) | `01fa2db` | 5 réussis | lève les 3 erreurs de `services`, par relance ciblée |
| assistant | `01fa2db` | 116 réussis | complète |
| data | `01fa2db` | **116 réussis** | complète, 1 h 49 avec deux mises en veille (chargeur débranché) |
| navigateur | `01fa2db` | 216 réussis, 2 ignorés, **2 échecs** | complète ; échecs analysés au §2 |
| catalogue (ciblée) | corrections | 21 réussis, 1 échec | correction incomplète, reprise ensuite |
| assistant | corrections | **120 réussis** | complète |
| navigateur (ciblé) | corrections | 70 réussis, puis 51 réussis | fichiers touchés seulement |
| catalogue et assistant client (ciblée) | `1aa17c2` | 38 réussis, **1 échec** | voir ci-dessous |
| unitaires (hook) | `1aa17c2` | 13 étapes sur 13 ; assistant 428, catalogue 84 | simulés |

**L'échec restant : isolation entre clients, `test_two_customers_each_see_only_their_own_orders_through_the_assistant`.** Les contrôles de propriété de ce test sont passés (chaque client ne liste que ses commandes). La dernière assertion cherche le numéro de commande de l'autre client (« 554 ») dans **tout** le JSON de la réponse, qui contient des horodatages à la microseconde et un identifiant aléatoire. Rejoué : 4 réussites sur 4, et réussi dans la passe assistant 120/120. Une coïncidence de chiffres est **probable mais non prouvée** (emplacement non conservé). L'assertion n'a pas été modifiée ; la resserrer sur les champs métier est à décider.

## 8. Images exécutées à la fin

stock `409c04d2836a`, repairs `1b8ea774e7b5` (commits jusqu'à `dc87ae4`) ; orders et payment : images JPA de `4416498` ; **assistant `f5dc6ba376a6`** (99 fichiers) et **catalog `0ef303fc07cf`** (38 fichiers), comparés au commit `1aa17c2` : aucun écart.

## 9. Limites et travail restant

1. Pas de passe complète de toutes les suites sur `1aa17c2`.
2. Ouvertes : 503 (atténué) ; test d'isolation ci-dessus ; réponse française de procédure ; noms internes dans la navigation ; valeurs factices `FOUNDRY_*`.
3. Traduction anglaise du corpus à relire ; à mettre à jour avec chaque changement du français.
4. Copie de publication non mise à jour ; rien n'est poussé.
5. Natif et Stripe non exécutés. Aucun e-mail externe.
