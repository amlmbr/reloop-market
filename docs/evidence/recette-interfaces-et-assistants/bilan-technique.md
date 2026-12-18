# Bilan technique : anomalies, assistants, alertes, e-mails, paiements, suites

État au 2026-12-16. Branche `recette-anomalies-20261216`, non poussée. Dernier commit de code : `092a878`.

**À lire avant les chiffres.** Aucune passe complète de toutes les suites n'a été rejouée sur `092a878` : les suites backend indépendantes (db, auth, services, repairs, data) datent de révisions antérieures. Seules les suites touchées et le navigateur sont rejoués sur la version finale.

## Synthèse avant publication

Rapports détaillés : [front-office](rapport-front-office.md) et [back-office](rapport-back-office.md).

**Correspondance source et copie de publication.** Les 10 commits `5cce73d..2c0e64a` de la source ont été reportés sur `1391129` : la source `2c0e64af61261eff4f9c45e63b893d5f298b3f1b` (dernier code : `092a878`) correspond à la copie `e5eb0b7701bf8fc8ccf5afc1848a85a6fa5c766f`. La présente synthèse est un commit documentaire ajouté ensuite ; elle ne change aucun code.

### Derniers résultats

| Vérification | Révision testée | Résultat | Portée |
|---|---|---|---|
| Intégration assistant (pile réelle) | `092a878` | **142 réussis** | image comparée au commit : aucun écart |
| Recette avec le vrai modèle (`llama3.2`) | `092a878` | **27 vérifiés, 0 partiel, 0 échec** | même image, exécutée sur batterie ; contenu contrôlé pour les procédures, le guide et le cas sans source, forme seulement pour les autres réponses libres |
| Navigateur complet | `092a878` | **218 réussis, 2 ignorés, 0 échec** | ignorés : Stripe ; téléphone émulé |

Les suites db, auth, services, repairs et data n'ont pas été rejouées sur `092a878` (§7).

### Anomalies

| Anomalie | Statut | Détail |
|---|---|---|
| Photo d'un produit neuf absente en boutique | **corrigée et vérifiée** | recherche par référence du catalogue et test trop faible ; passe navigateur complète sans échec |
| Alerte « panier abandonné » absente | **corrigée et vérifiée** (test) | le moteur fermait l'alerte factice |
| Procédure et « How does ReLoop work? » sans réponse utile ; « je ne trouve pas » à tort en français ; demandes mixtes amputées | **corrigées et vérifiées pour les cas testés** | voir §3 |
| 503 repairs → stock | **atténuation**, anomalie **non résolue** | le 503 n'a jamais été reproduit ; les latences qui le rendent possible sont réduites |
| Document présenté pour une question qu'il ne traite pas | **ouvert** | 8 questions voisines sur 12 (§3) |
| Ancien échec d'isolation entre clients | **ouvert** (inexpliqué) | test précisé, réussi depuis ; faux positif non prouvé |
| Traduction anglaise du corpus | **ouvert** | non relue par une personne |
| Noms internes dans un message de navigation ; valeurs factices `FOUNDRY_*` ; poids du modèle fine-tuné seulement dans `Téléchargements` | **ouverts** | §3 et §9 |

### Différences de la copie de publication

| Différence | Contenu |
|---|---|
| Seulement dans la source | configuration locale de l'outil de travail (consignes et méthode), `suivi-poste.log` et `suites/chaine.txt` (relevés d'alimentation du poste de développement) |
| Seulement dans la copie | `docs/design/` : trois documents reprenant la méthode de design |
| Texte différent | `README.md` (reprend les règles de la configuration locale), `AGENTS.md`, `.gitignore`, `docs/design/reloop-art-direction.md`, `docs/evidence/diagnostic-20261213/README.md` |

**Aucune fonctionnalité n'est retirée** : hors ces fichiers de documentation et de journaux, les deux arbres sont identiques (code, configuration, tests, scripts, CI, Docker). Aucun code, test ou script de la copie n'utilise un fichier absent. Dans la copie : tests unitaires assistant 443, catalogue 84, réparations 109, contrats 63, en-têtes de code, tous réussis. Les tests qui demandent la pile n'y ont pas été rejoués.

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
- **Après correction** : `admin-product-photo` 6/6 à deux reprises puis dans la passe complète sur `092a878` ; test d'intégration dédié réussi. L'API HTTP et les contrats sont inchangés.

### C. Alerte « panier abandonné » absente de la liste : **cause prouvée, test corrigé**
- Spark a fermé l'alerte de test à 13:31:54.7 (`alerts_resolved: 1`) ; le test l'a cherchée à 13:31:57.4. L'alerte injectée n'avait aucun panier réel : le moteur avait raison.
- Le test lève maintenant l'alerte juste après un passage du moteur (témoin), avec un délai de test porté à 150 s. Aucune assertion modifiée. Relance : `admin-alerts` 5/5.

## 3. Assistants

**Instructions** : `Backend/services/assistant-service/app/prompts/` (règles communes, profils interne et client, manifeste, journal), version `2026-12-16.1`. **Règle de langue** (code) : demande explicite, puis langue du message, contexte, interface, français. **Garde-fou** : une seule réécriture sans outil, rejetée si nombres, références, statuts, liens, sources, négations ou conditions changent ; alors la réponse d'origine est conservée et la limite le dit.

**Fournisseur réellement exécuté** : modèle local `llama3.2` par Ollama ; embeddings `bge-m3` locaux. **Azure : le service l'annonce `NOT_CONFIGURED`** (« `FOUNDRY_AUTH=entra` mais le paquet `azure-identity` n'est pas installé ») ; il n'a pas été exécuté. Les variables `FOUNDRY_*` de ce poste contiennent pourtant des valeurs factices : `scripts/setup.py` génère une valeur aléatoire pour toute variable vide de `.env.example` (antérieur à ce chantier, non corrigé ; avec ce paquet ou `api_key`, elles passeraient le contrôle de configuration).

**Réponses composées par le code** :
- question de procédure (assistant du personnel, français ou anglais) : recherche dans les documents autorisés au rôle ; document présenté avec son titre et sa source, sinon « aucune procédure trouvée » ;
- demande « procédure et action » : la navigation passe par les règles et les droits, la procédure est ajoutée ;
- « comment fonctionne ReLoop ? » : sections du guide public et paiement simulé.

**Approbation.** Les documents sources sont des documents de démonstration (`synthetic: true`), versionnés et réservés à des rôles : **aucun champ ni circuit d'approbation n'existe**, ils ne sont donc pas dits « approuvés ». Leur **traduction anglaise** (`corpus/en/`), faite par l'assistant de développement, **n'a été ni relue ni approuvée par une personne** ; la réponse en anglais le signale.

**Modèle de rédaction `reloop-rag`** : `Qwen2.5-1.5B-Instruct` adapté par LoRA (400 exemples, Google Colab, ADR-027). Vérifié sur ce poste : le modèle installé dans Ollama correspond au fichier `reloop-rag-q8.gguf` du 09/12 (empreinte `52288c86…`), rangé dans `Téléchargements`, **hors dépôt** ; code et données d'entraînement sont dans `ml/` ; l'adaptateur présent dans `D:\reloop-ml` est celui de la première version, **celui de la version installée n'a pas été retrouvé**. Il ne rédige plus les procédures pures.

### Seuil « cette source traite la question » : calibration et limites

Recherche sémantique `bge-m3`, rôle administrateur, 10 documents (`calibration-seuil/mesure.py`, résultat du 16/12).

| Jeu | Questions | Score du premier passage |
|---|---|---|
| couvertes par le corpus (6 en français, 5 en anglais) | 11 | 0,645 à 0,829 |
| hors sujet (6 en français, 5 en anglais) | 11 | 0,358 à 0,533 |
| **voisines non couvertes**, mesurées après le choix | 12 | **10 au-dessus de 0,58** (jusqu'à 0,767) |

- Seuil retenu : **0,58**. Il a été choisi et « validé » sur les mêmes 22 questions : pas de jeu de contrôle séparé. Questions écrites par le développeur, pas par des utilisateurs ; une seule mesure ; à refaire si le modèle d'embedding ou le corpus change.
- **Décision finale** (seuil et règle du cas contraire, `calibration-seuil/decision.py`) : 11 questions couvertes sur 11 présentées, 0 hors sujet sur 11, **10 voisines sur 12** encore présentées. Pour deux d'entre elles (« contrôle conforme », en français et en anglais), le document présenté est désormais celui de la certification, qui répond ; **les 8 autres reçoivent un document qui ne traite pas la question** (lecture faite par le développeur).
- **La similarité ne prouve pas que le document répond.** Une règle écarte le cas contraire (« non conforme » pour une question sur « conforme ») ; elle ne couvre que cette forme de négation. Des questions comme « annuler une réparation » ou « réclamation d'un fournisseur » peuvent encore recevoir un document qui ne les traite pas. Le titre est affiché et la réponse demande de le vérifier.
- Le repli par mots-clés (sans embeddings, 60 % des mots porteurs) **n'est pas calibré**.

### Recette avec le vrai modèle : contrôles automatiques et qualité du contenu

| Passe | Code | Ce que les contrôles vérifiaient | Résultat automatique | Lecture du contenu |
|---|---|---|---|---|
| 1 | avant le garde-fou de langue | langue, droits, actions, sources | 23 / 2 partiels / 1 échec | — |
| 2 | image `e7592d144c76` | idem | 26 vérifiés | non lue en détail |
| 3 | `01fa2db` | idem | 26 vérifiés | **2 réponses anglaises sans contenu utile** |
| 4 | assistant de `1aa17c2` | idem **plus les éléments attendus** pour les procédures et le guide | 25 vérifiés, 1 partiel | procédure en français précédée de « je ne trouve pas » |
| 5 | avant `092a878` | idem, plus une question sans source | 27 vérifiés | — |
| 6 | `092a878` | idem | **27 vérifiés** (sur batterie) | voir ci-dessous |

Fichiers : `assistants/` (passes 1 et 2), puis `assistants/image-01fa2db/`, `image-correctifs/`, `image-finale/`, `image-finale-2/`. Les changements de code entre passes expliquent les écarts : ce n'est pas de la variabilité.

Qualité du contenu, état final :
- **Vérifié sur le contenu** : procédure en anglais et en français (étapes et `PROC-QC-001`), question sans source, guide ReLoop dans les deux langues, demandes mixtes avec navigation (tests sur la pile).
- **Défaut de formulation non corrigé** : un message de navigation peut citer `route_id` et `alerts`.
- Les autres réponses libres du modèle ne sont contrôlées que sur la forme.

**Suites assistant** : 415, 428, puis **443** tests unitaires ; intégration sur la pile 116 (`01fa2db`), 120, 138, puis **142/142** (`092a878`).

**Tests modifiés** : quatre tests unitaires utilisaient une question de procédure pour éprouver la boucle du modèle ; leur question a changé. L'un attend désormais un refus `ROUTE_FORBIDDEN` (statut `error` au lieu de `denied`) et vérifie toujours qu'aucune page n'est ouverte, qu'aucun brouillon n'est créé et qu'aucune API métier n'est appelée.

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
| assistant | avant `092a878` | 138 réussis | complète |
| assistant | `092a878` | **142 réussis** | complète |
| unitaires (hook) | `092a878` | 13 étapes sur 13 ; assistant 443 | simulés |
| navigateur complet | `092a878` | **218 réussis, 2 ignorés, 0 échec** | complète, une seule fois, sans veille (41 min) ; ignorés : `customer-stripe` |

**Isolation entre clients : l'ancien échec reste inexpliqué.** Le 16/12, l'assertion « 554 absent de tout le JSON » a échoué une fois ; les contrôles de propriété du même test étaient passés et l'emplacement n'a pas été conservé. Une coïncidence avec un horodatage ou un UUID est **probable, non prouvée** : il n'est pas classé comme faux positif.
Le test a été précisé, sans réduire sa couverture : chaque clé et valeur exposée est parcourue (texte, sources, liens, actions, limites, erreurs, messages de conversation), le numéro d'autrui est cherché comme nombre isolé, des données fictives distinctives du client B (modèle d'équipement, dossier, ticket, montant de 714,00 €) sont cherchées partout, B sert de témoin, les accès directs de A aux ressources de B doivent répondre 404, et un échec donne le chemin JSON et l'élément fautif. Aucun résultat brut d'outil n'est exposé au client (vérifié). Résultat : réussi dans les passes 138 et 142.

## 8. Images exécutées à la fin

stock `409c04d2836a`, repairs `1b8ea774e7b5` (commits jusqu'à `dc87ae4`) ; orders et payment : images JPA de `4416498` ; **assistant `81bbd78ae546`** (99 fichiers) et **catalog `0ef303fc07cf`** (38 fichiers), comparés au commit `092a878` : aucun écart.

## 9. Limites et travail restant

1. Pas de passe complète de toutes les suites sur `092a878`.
2. Ouvertes : **503 atténué, non résolu** ; ancien échec d'isolation inexpliqué ; documents voisins présentés pour des questions non couvertes ; noms internes dans la navigation ; valeurs factices `FOUNDRY_*`.
3. Traduction anglaise **non relue par une personne** ; à mettre à jour avec chaque changement du français.
4. Poids du modèle fine-tuné conservés seulement hors dépôt, dans `Téléchargements`.
5. Copie de publication préparée, rien n'est poussé. Natif et Stripe non exécutés ; aucun e-mail externe.
