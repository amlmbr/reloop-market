# Photos, bibliothèque d'images, multisecteur et préparation B2B

Date : 2026-12-17. Branche `recette-anomalies-20261216`, commits locaux, **rien poussé**. Décision : [ADR-040](../../adr/ADR-040-referentiels-et-bibliotheque-d-images.md). Positionnement et B2B : [positionnement-et-b2b.md](../../architecture/positionnement-et-b2b.md). Images : [audit-images.md](audit-images.md).

## Ce qui fonctionne aujourd'hui
- **Image d'un produit, à la création comme à la modification**, trois choix : une image de la bibliothèque, l'import d'une nouvelle (enregistrée dans la bibliothèque puis associée), ou aucune (« Photo indisponible »).
- **Bibliothèque partagée** : miniatures, recherche, filtres (secteur, catégorie, nature de la photo, fabricant et modèle), pagination ; titre, description, texte alternatif, provenance, licence, crédit. Un même fichier n'est stocké qu'une fois. Retirer une association ne supprime jamais l'image ; la suppression d'une image encore utilisée est refusée.
- **Droits contrôlés par le serveur** : l'écriture est réservée au gestionnaire du catalogue et à l'administrateur ; l'analyste lit. Type réel et taille du fichier vérifiés ; l'import exige la provenance et la déclaration des droits.
- **Secteurs, catégories et natures paramétrables** : un administrateur ajoute un secteur dans les Réglages, sans redéploiement ; produits, filtres, bibliothèque et recherche de l'assistant le prennent en compte.
- **Photos** : 42 produits actifs sur 49 ont une photo (47 publiés : 41 avec, 6 sans ; les 2 autres sont des brouillons). 24 photographies sous licence ajoutées ; 33 jugées cohérentes, 9 approximatives, aucune inadaptée.
- Parcours client existant conservé ; une entreprise n'accède qu'à ses propres données (comportement antérieur, inchangé).

## Réconciliation des comptes
| | Total | Avec photo | Sans photo |
|---|---|---|---|
| Actifs publiés (visibles en boutique) | 47 | 41 | 6 : ACC-0001, ACC-0002, AERMOT-0001, AERMOT-0002, AUTPMP-0001, SNS-0005 |
| Actifs en brouillon | 2 | 1 : ACC-0005 | 1 : ACC-0004 |
| **Actifs** | **49** | **42** | **7** |
| Inactive (publiée puis archivée) | 1 | 0 | 1 : ACC-0003 |
| **Toutes les références** | **50** | **42** | **8** |

## Limites des neuf références à illustration approximative
Six images pour neuf références. Aucune ne renseigne sur la forme, les dimensions, les connecteurs ni la compatibilité de la pièce.

| Références | Ce que montre la photo | Ce qu'elle ne montre pas |
|---|---|---|
| AUTBRD-0001, AUTBRD-0002 | unité de commande d'un moteur électrique Audi, en coupe | un calculateur de moteur thermique ou de boîte de vitesses : boîtier et connectique différents |
| AERBRD-0001, AERBRD-0002 | carte nue d'un calculateur de la sonde spatiale Phobos (1985) | un FADEC ou un calculateur de pilotage automatique d'avion, fournis en boîtier |
| AERSNS-0001, SNS-0002 | capteur de pression à souder sur carte | un capteur de pression cabine ou un transmetteur industriel, avec leur raccord |
| AERSNS-0002 | sonde à thermocouples d'un banc d'essai de réacteur (NASA) | une sonde de température de série d'un moteur d'avion |
| AERPMP-0001 | pompes hydrauliques en place dans le Hughes H-4 (1947), vue d'ensemble | une pompe de commande de vol isolée et actuelle |
| AUTACC-0002 | flexibles d'une machine, parmi d'autres organes | une durite automobile et ses embouts |

## Caractéristiques de démonstration (corrigées le 2026-12-17)
Les références sont fictives et toutes les valeurs techniques étaient **tirées au hasard** (par exemple 230 V sur une pièce automobile, plage en mL/s sur un capteur de vitesse, type « raccord » pour un filtre).

- **Conservé, car prouvé par le libellé** : grandeur mesurée d'un capteur, type d'un accessoire. Référence fabricant et révision des cartes, identifiants fictifs, conservés.
- **Non renseigné** : tension, débit, pression, puissance, vitesse, plage, alimentation, dimensions, connecteurs.
- Description et étiquette d'état alignées sur l'état de la référence (une pièce « neuve de surplus » n'est plus décrite comme reconditionnée).
- Saisie : un champ technique peut être laissé vide ; il doit rester présent et une valeur fournie est toujours contrôlée. Affiché « Non renseigné » en boutique.
- **Pression : aucune unité confirmée** (le back-office disait kPa, la boutique bar, et aucune source ne tranche). Les libellés n'en affichent plus ; une valeur saisie est suivie de « unité non confirmée ». Même réserve pour l'unité de débit (L/h), laissée telle quelle.
- **Réensemencement** : un champ n'est remplacé que s'il porte encore la valeur générée auparavant. Vérifié sur la pile : caractéristiques, description, image choisie et photo retirée sont conservées ; les anciennes valeurs sont actualisées, y compris sur une fiche dont seule la photo a changé.
- **Jamais zéro** : une valeur inconnue reste vide dans l'API, au formulaire et à l'écran (scénario navigateur dédié).

## B2B : utilisable, préparé, à développer
| | Contenu |
|---|---|
| **Utilisable aujourd'hui** | une entreprise = une fiche client avec **un seul compte** ; commande au prix catalogue, paiement simulé, suivi de livraison, réparations ; accès limité à ses propres données. C'est le parcours d'un client ordinaire : **aucune fonction propre au B2B**. |
| **Préparé, inutilisable en l'état** | colonne `customer_type` et table `company_members` avec leurs contraintes. Aucune application ni API ne les lit ou ne les écrit. |
| **À développer** | plusieurs utilisateurs et leurs rôles, invitations, devis, bon de commande, paiement différé, facturation et TVA, tarifs et conditions par entreprise. |

## Lanceur PowerShell
Cause de l'échec : sous PowerShell 5.1, quand la sortie est **redirigée** (`*>` ou `2>&1`), `$ErrorActionPreference = "Stop"` transforme un message normal d'un programme sur la sortie d'erreur en arrêt du script. Sans redirection, il fonctionnait. Les six lanceurs concernés sont corrigés : seul le code de sortie décide.

| Essai (après correction, l'un après l'autre) | Code de sortie |
|---|---|
| `start-backend.ps1` avec une option invalide, sortie redirigée | 2 |
| `start-backend.ps1`, sortie redirigée | 0 (64 s) |
| `start-backend.ps1`, commande du guide | 0 (68 s) |
| `start-frontend.ps1`, sortie redirigée | 0 |

`start-full.ps1`, `start-all.ps1`, `stop-all.ps1` et `Frontend/start-dev.ps1` : corrigés de la même façon, **non relancés**.

## Vérification engagée le 2026-12-17 (après reconstruction des images)
| Série | Résultat |
|---|---|
| Niveaux rapides (13 étapes) | réussis |
| Java (JUnit dans Docker) | réussi |
| Base de données | 154 réussis et 2 échecs, puis **157/157** après correction |
| Descripteurs du catalogue (refus d'une catégorie inconnue) | 3/3 |
| Réensemencement et descripteurs | 4/4 |
| Navigateur, formulaire produit et bibliothèque | 11 réussis et 1 échec, puis le fichier corrigé 7/7 |
| Contrat et unitaires du catalogue, après correction des données | 66 et 104 réussis |
| **Services, auth, réparations, assistants, données, navigateur complet** | **en attente du chargeur, non exécutés** |

Les deux échecs de la base : le schéma MongoDB acceptait désormais une catégorie inconnue bien formée (**le « 156 réussis » annoncé plus tôt avait été mesuré avant l'application de ce schéma** ; la garantie est portée par le service, ADR-040) ; le conteneur de la tâche de migration pointait vers un ancien identifiant d'image et a été recréé. L'échec navigateur : le scénario cherchait « contrôlée », mot retiré des descriptions.

## Résultats antérieurs du même jour
| Niveau | Résultat | Moment |
|---|---|---|
| Sans pile (`scripts/run_tests.py` : secrets, en-têtes, types, unitaires, contrat) | tout OK (catalogue 103, assistant 445, contrat 63) | 2026-12-17, avant le commit des photos |
| Base de données (`tests/integration/db`) | 156 réussis | après la migration V6 |
| Pile : bibliothèque, photos, recherche, disponibilité | 30 réussis | après reconstruction des images |
| Pile : conformité des nouvelles routes au contrat | 16 réussis | idem |
| Pile : bibliothèque et photos, après correction du nettoyage | 23 réussis, aucun reste | après les nouvelles photos |
| Pile : assistant client | 24 réussis | 2026-12-17 |
| Navigateur ciblé (bibliothèque, photo, produits, catalogue, accueil) | 43/43, puis après les nouvelles photos 55 réussis et 1 échec | 2026-12-17 |
| Navigateur, fichier corrigé relancé seul | 6/6 | après correction |
| Affichage de la boutique | 47 cartes et 47 fiches, aucun écart | 2026-12-17 |

L'échec navigateur venait des données : le scénario attendait un capteur aéronautique sans photo. La vérification « Photo indisponible » porte désormais sur les moteurs aéronautiques, qui n'en ont pas. **Ce n'est pas une passe navigateur complète.**

## Limites
- **Pas encore rejoués** : suite navigateur complète, suites `services`, `data`, `auth`, `repairs` et assistants. **Android et iOS non exécutés.**
- L'appariement des réparations ne connaît que les cinq catégories d'origine.
- L'assistant ne reconnaît un secteur ajouté que si le message contient « secteur » ou « domaine ».
- Toutes les photos sont des illustrations de famille ; aucune photo d'exemplaire ni de modèle exact. 7 produits actifs restent sans photo, avec la raison dans l'[audit](audit-images.md).
- Les photos ajoutées alourdissent le dépôt (environ 16 Mo par application, 19 Mo d'originaux).
- Le 503 repairs vers stock reste **non résolu** (hors de ce chantier).
