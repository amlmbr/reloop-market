# Matrice de clôture des 12 exigences

État au 2026-12-16. Code : `092a878`. Statuts : **vérifié**, **partiel**, **en échec**, **non vérifié**, **absent**. « Vérifié » porte sur les cas exécutés, pas sur toutes les situations possibles. Résultats détaillés : [bilan technique](bilan-technique.md).

| # | Exigence | Réalisation | Statut | Vérification exécutée | Preuve | Correction restante |
|---|---|---|---|---|---|---|
| 1 | CI du commit publié `1391129` | lecture job par job, aucun job manuel lancé | **vérifié** | 2 jobs réussis, 2 ignorés (déclenchement manuel) | bilan §1 | les jobs de pile complète ne tournent pas en CI automatique ; aucun commit de ce chantier n'a de CI (rien n'est poussé) |
| 2 | Anomalies : 503 repairs → stock, photo produit | 503 : reconnexion anticipée et préchauffage ; photo : recherche par référence et test corrigés | **partiel** | latences mesurées avant/après ; navigateur complet 218 réussis | bilan §2 ; `anomalies/` | **503 non résolu** (jamais reproduit) ; photo corrigée |
| 3 | Instructions versionnées des assistants | blocs communs et profils, manifeste, journal ; droits vérifiés côté serveur | **vérifié** | unitaires 443 (manifeste, absence de doublon, droits) | `Backend/services/assistant-service/app/prompts/`, `README.md` du service | — |
| 4 | Règle de langue | décidée par le code, messages fixes en deux langues, garde-fou de réécriture | **vérifié** (français, anglais) | unitaires ; recette réelle 27/27 | `tests/unit/test_language_and_prompts.py`, `assistants/image-finale-2/` | autres langues : suivies par le modèle, messages fixes en anglais ; non testées avec le vrai modèle |
| 5 | Tests des deux assistants avec le fournisseur réel | `llama3.2` local ; réponses documentaires composées par le code | **partiel** | intégration 142/142 ; recette 27/27 | `suites/final2-assistant.log`, `final2-recette.log` | 8 questions voisines sur 12 reçoivent un document hors sujet ; réponses libres contrôlées sur la forme seulement ; Azure non exécuté ; bascule entre fournisseurs prouvée avec des simulés seulement |
| 6 | Espace livreur | back-office `/courier`, rôle `courier` ; incidents et confirmation par quantité | **vérifié** (web) | comptes `courier.a` et `courier.b` ; affectations simultanées ; `admin-deliveries` 2 | rapport back-office ; `suites/services.log` | preuve de livraison (photo, signature) **absente** ; application native **non vérifiée** |
| 7 | Tableau de bord client | page « Mon espace » (`/dashboard`) créée | **vérifié** (web) | `customer-dashboard` 6/6 dans la suite complète | rapport front-office | natif non vérifié |
| 8 | Alertes | 5 règles (Spark, Flink), traitement par rôle, aucune pour le client | **vérifié** | suite `data` 116/116 (déclenchement réel des 5 règles, cycle, doublons, rejeu, reprise) sur `01fa2db`, composants inchangés depuis ; `admin-alerts` 5/5 | bilan §4 ; `suites/data-01fa2db.log` | — |
| 9 | E-mails | alertes métier, alertes techniques, rapport hebdomadaire, tous captés par Mailpit | **partiel** | suite `data` (contenu, doublons, reprise après panne SMTP, lien d'alerte) ; 500 messages captés : tous adressés à `@reloop.example` ; aucun jeton dans le plus récent de chaque type relu | bilan §5 | **lien du rapport hebdomadaire non vérifié** (présent dans le code, plus de message capté à relire) ; livraison SMTP externe non vérifiée ; aucun e-mail client |
| 10 | Paiements | fournisseur simulé par défaut ; Stripe test optionnel | **partiel** | suite `services` sur `5831ea2` (paiement, refus, rejeu, inconnu, réconciliation, annulation), services inchangés depuis | bilan §6 ; `suites/services.log` | **Stripe non vérifié** : 10 tests ignorés (faux serveur absent) et 2 scénarios navigateur (configuration désactivée) |
| 11 | Recette de toutes les interfaces | tableaux écran par écran | **partiel** | navigateur complet 218 réussis, 2 ignorés, sur `092a878` | rapports front-office et back-office ; [audit des images](audit-images.md) | clavier, actualisation et téléphone ne sont pas vérifiés un par un sur chaque écran ; db, auth, services, repairs non rejoués sur le code final ; **Android et iOS non vérifiés** ; 4 photos inadaptées |
| 12 | Rapports, preuves et clôture | deux rapports, bilan, matrice, audit, guide ; commits locaux ; copie préparée | **vérifié** | contrôle des secrets ; hook 13/13 à chaque commit | ce dossier | publication (push) non faite, sur décision de l'utilisateur |

## Chantier complémentaire du 2026-12-17

Les lignes ci-dessus décrivent l'état du 2026-12-16 (code `092a878`). Depuis :

| # | Exigence | Statut | Preuve | Reste |
|---|---|---|---|---|
| 13 | Photos du bon type de pièce, associations trompeuses retirées | **partiel** | [audit des images](audit-images.md) | 7 produits actifs sans photo ; 9 photos approximatives |
| 14 | Bibliothèque d'images et trois choix au back-office | **vérifié** (web) | [rapport](rapport-photos-bibliotheque-multisecteur.md) | natif non vérifié |
| 15 | Secteurs paramétrables, plateforme multisectorielle | **vérifié** pour catalogue, filtres, bibliothèque | [positionnement](../../architecture/positionnement-et-b2b.md) | réparations limitées à cinq catégories |
| 16 | Préparation du B2B | **préparé**, non développé | migrations `orders` V5 et V6 | utilisateurs d'entreprise, devis, facturation, conditions |

La ligne 11 (« 4 photos inadaptées ») est soldée par la ligne 13.

## Rapports du chantier

| Document | Fichier |
|---|---|
| Rapport front-office | [rapport-front-office.md](rapport-front-office.md) |
| Rapport back-office | [rapport-back-office.md](rapport-back-office.md) |
| Bilan technique | [bilan-technique.md](bilan-technique.md) |
| Photos, bibliothèque, multisecteur, B2B | [rapport-photos-bibliotheque-multisecteur.md](rapport-photos-bibliotheque-multisecteur.md) |
| Matrice des exigences | ce fichier |
| Audit des images | [audit-images.md](audit-images.md), [images/](images/) |
| Guide de lancement Windows | [guide-lancement-windows.md](../../guide-lancement-windows.md) |
| Preuves | [suites/](suites/), [assistants/](assistants/), [anomalies/](anomalies/), [calibration-seuil/](calibration-seuil/) |
