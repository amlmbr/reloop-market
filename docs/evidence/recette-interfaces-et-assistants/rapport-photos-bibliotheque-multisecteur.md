# Photos, bibliothèque d'images, multisecteur et préparation B2B

Date : 2026-12-17. Branche `recette-anomalies-20261216`, commits locaux, **rien poussé**. Décision : [ADR-040](../../adr/ADR-040-referentiels-et-bibliotheque-d-images.md). Positionnement et B2B : [positionnement-et-b2b.md](../../architecture/positionnement-et-b2b.md). Images : [audit-images.md](audit-images.md).

## Ce qui fonctionne aujourd'hui
- **Image d'un produit, à la création comme à la modification**, trois choix : une image de la bibliothèque, l'import d'une nouvelle (enregistrée dans la bibliothèque puis associée), ou aucune (« Photo indisponible »).
- **Bibliothèque partagée** : miniatures, recherche, filtres (secteur, catégorie, nature de la photo, fabricant et modèle), pagination ; titre, description, texte alternatif, provenance, licence, crédit. Un même fichier n'est stocké qu'une fois. Retirer une association ne supprime jamais l'image ; la suppression d'une image encore utilisée est refusée.
- **Droits contrôlés par le serveur** : l'écriture est réservée au gestionnaire du catalogue et à l'administrateur ; l'analyste lit. Type réel et taille du fichier vérifiés ; l'import exige la provenance et la déclaration des droits.
- **Secteurs, catégories et natures paramétrables** : un administrateur ajoute un secteur dans les Réglages, sans redéploiement ; produits, filtres, bibliothèque et recherche de l'assistant le prennent en compte.
- **Photos** : 42 produits actifs sur 49 ont une photo (47 publiés : 41 avec, 6 sans ; les 2 autres sont des brouillons). 24 photographies sous licence ajoutées ; 33 jugées cohérentes, 9 approximatives, aucune inadaptée.
- Parcours client existant conservé ; une entreprise n'accède qu'à ses propres données (comportement antérieur, inchangé).

## Préparé pour le B2B (sans effet fonctionnel)
- Migrations `orders` V5 et V6 : type de client (professionnel par défaut) et table des utilisateurs rattachés à une entreprise (rôles titulaire, acheteur, lecteur), avec contraintes d'isolation au niveau de la base.
- Matrice des droits cibles et règle d'isolation décrites dans le document de positionnement. **Aucun écran ni aucune API n'utilise cette table.**

## À développer
Invitation et gestion des utilisateurs d'une entreprise, application des rôles, devis, commandes professionnelles, facturation, conditions commerciales.

## Tests réellement exécutés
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
- **Non rejoués sur ce code** : suite navigateur complète, suites `services`, `data`, `auth`, `repairs` et assistant interne. **Android et iOS non exécutés.**
- L'appariement des réparations ne connaît que les cinq catégories d'origine.
- L'assistant ne reconnaît un secteur ajouté que si le message contient « secteur » ou « domaine ».
- Toutes les photos sont des illustrations de famille ; aucune photo d'exemplaire ni de modèle exact. 7 produits actifs restent sans photo, avec la raison dans l'[audit](audit-images.md).
- Les photos ajoutées alourdissent le dépôt (environ 16 Mo par application, 19 Mo d'originaux).
- Le 503 repairs vers stock reste **non résolu** (hors de ce chantier).
