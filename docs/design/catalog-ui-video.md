# Catalogue produits, interfaces et film d'accueil — conception et état (2026-11-20)

Décision : [ADR-014](../adr/ADR-014-catalogue-descripteurs-et-film-accueil.md). Preuves : `docs/evidence/cloture-20261120/` (captures dans `captures/`).

> **Mise à jour 2026-11-23** : les visuels « illustration indicative » décrits ci-dessous ont été remplacés par des photographies réelles de famille de pièces (ou « Photo indisponible »). Voir [reloop-art-direction.md](reloop-art-direction.md) et [../assets/README.md](../assets/README.md). Les passages qui parlent d'illustrations dessinées sont historiques.


## 1. Modèle du catalogue (compatible, extensible)
Le catalogue MongoDB reste **propriétaire** des références et de leurs caractéristiques ; le service Stock (PostgreSQL) reste **propriétaire** des quantités, exemplaires, contrôles et réservations. Le tableau de produits n'est qu'une **représentation** de ces deux sources.

| Champ affichable | Source | Remarque |
|---|---|---|
| `productId`, SKU ReLoop | Mongo | `manufacturerRef` (**nouveau**) = référence du fabricant si connue, distincte du SKU |
| Nom, catégorie, description, attributs de la catégorie | Mongo | attributs variables validés par catégorie (validateur Mongo + Pydantic) |
| **Secteur** (`AUTOMOTIVE`, `AERONAUTICS`, `INDUSTRIAL`), **famille d'équipement**, **marque** | Mongo (**nouveaux**, facultatifs) | `null` = « Non renseigné » à l'écran ; le café du jeu historique est « industriel » |
| Compatibilités | Mongo | `equipmentModel`, `validated`, `source`, `verifiedAt` : l'écran affiche la source et l'état de validation, ou « source non renseignée » |
| Prix en centimes, devise, statut (`ACTIVE`/`INACTIVE`), publication | Mongo | prix toujours relu du catalogue par `orders-service` |
| Images et provenance | Mongo (`images[]` : `path`, `source`, `license`, `isPlaceholder`) | **aucune photographie** n'est enregistrée : les visuels sont des **illustrations générées** (`isPlaceholder = true`, source « illustration générée ReLoop (non photographique) ») ; l'interface les étiquette « Visuel indicatif » |
| Dates de mise à jour, version | Mongo | concurrence optimiste (`expectedVersion`) |
| **Disponibilité** | **Stock** (`GET /v1/availability`) | quantité disponible = physique − réservé ; l'écran indique l'heure de lecture ; si Stock est injoignable : « Stock indisponible » |
| Référence **vs** exemplaire | Stock | l'exemplaire (numéro de série, grade A/B/C, provenance, contrôle) n'est visible que du personnel ; la fiche client le rappelle |

Changements de contrat (rétrocompatibles) : `Backend/contracts/graphql/catalog.graphql` — enum `Sector`, champs `sector`, `equipmentFamily`, `brand`, `manufacturerRef` sur `Product`, `CreateProductInput`, `UpdateProductInput` ; `ProductFilter.sector`, `ProductFilter.brand` ; tri `SKU_ASC` ; recherche par **préfixe de référence** (SKU et référence fabricant, sans casse) en plus du texte nom/description. Validateur MongoDB (`init-catalog.js`) étendu (`additionalProperties: false` conservé) + 3 index (`sector_category_status_name`, `manufacturer_ref`, `brand`). Jeu de démonstration : secteur, famille et marque renseignés par un rattrapage idempotent (`seed.py`, champs absents seulement).

## 2. Back-office — tableau Produits (`Frontend/apps/admin/src/pages/CatalogPage.tsx`)
- **Bureau** : tableau (`role="table"`) : vignette, référence (+ référence fabricant), nom (+ marque), catégorie, secteur, prix HT, disponibilité Stock, statut. **Téléphone et tablette** : une carte par produit avec les mêmes informations et des boutons d'au moins 40 px.
- **Recherche** par nom, référence, description ; **filtres** catégorie, secteur, statut (actifs / archivés), état de publication ; **tri** explicite (nom, référence, prix, récents) ; **pagination** : tout est exécuté par l'API GraphQL ; **Réinitialiser (n)** compte les filtres actifs.
- **Détail** dépliable : identité, attributs de la catégorie, compatibilités avec source et validation, provenance des visuels, dates, version ; libellé « Non renseigné » pour tout champ absent.
- **Formulaire** création / modification : secteur, famille, marque, référence fabricant, attributs par catégorie, validation locale **et** serveur, saisie **conservée** en cas d'erreur, retour de succès ou d'erreur ; **archivage** (l'historique de commandes est conservé) ; **suppression** d'un brouillon : refus réel affiché (échec fermé tant que le contrôle « jamais commandé » n'est pas relié à `orders-service`).
- Droits : `admin` et `catalog_manager` écrivent (API et résolveurs GraphQL) ; `analyst`, `logistics`, `sales` lisent sans bouton d'écriture.

## 3. Front-office — catalogue et fiche
- Filtres **secteur** et catégorie, tri par référence, recherche par référence ; cartes : illustration étiquetée, prix, disponibilité Stock, secteur et marque ; réinitialisation ; panneau de filtres en feuille sur téléphone.
- **Fiche** : galerie (illustrations), prix, disponibilité, **identité de la référence**, caractéristiques, compatibilités avec source et état de validation (« Validée » / « Non validée »), boutons réels : **ajouter au panier** (désactivé si rupture) et **préparer une demande de réparation** (ouvre « Mes réparations »). Limites : le **détail des exemplaires** (série, provenance, contrôle) n'est pas exposé aux clients (droits Stock) ; aucun bouton de réservation d'exemplaire n'existe côté client (la réservation passe par le parcours de réparation).

## 4. Direction graphique, navigation, animations (état réel)
- **Palette** ivoire / jade profond / menthe (jetons `@reloop/design-tokens`) ; l'illustration du héros est désormais **neutre entre les secteurs** (anneau de réemploi autour de roues dentées et d'un disque, fond jade) — l'ancienne illustration représentait une machine à café ; le voile du héros est jade, plus bleu marine.
- **Navigation** (existante, vérifiée par les tests) : bureau = barre latérale groupée avec rail réductible et infobulles ; téléphone = burger (tiroir accessible) + barre inférieure des destinations prioritaires ; recherche, compte, notifications raccordés ; états de chargement, vide, erreur, indisponibilité et succès distincts.
- **Animations** : `react-native-reanimated` 4.7.1 (+ `react-native-worklets` 0.13.0) pour la navigation, l'apparition des cartes, les favoris, l'ajout au panier ; `CountUp` (compteurs, 700 ms, horloge monotone) ; **toutes supprimées** si le système demande la réduction des mouvements (`useReducedMotion`, `prefers-reduced-motion`). Aucune bibliothèque d'animation n'a été ajoutée dans ce chantier.
- **Accessibilité** : boutons-filtres exposant `aria-pressed`, tableau avec rôles `table/row/cell`, annonce du nombre de résultats (`aria-live`), focus rendu au bouton de lecture après fermeture du film, tout le parcours du formulaire au clavier (test).

## 5. Film d'accueil (`Frontend/apps/customer/src/homeui/HomeVideo.tsx`, React Native pur : expo-video sur Android, iOS et web)
- Fichiers dans `Frontend/apps/customer/public/media/` (copiés dans `dist/media/` par l'export) : `reloop-market-accueil.mp4` (reçu : 30,69 s, H.264 1260×720, AAC stéréo, **voix française**, remux sans ré-encodage), `.webm` (VP9/Opus, **source de secours** encodée à partir du MP4), `-poster.jpg` (affiche de 40 Ko), `.fr.vtt` (sous-titres alignés mot à mot sur le média final), `README.md` (sources et formats).
- **Chargement différé** : avant le clic, seule l'affiche est chargée (test : aucune requête MP4/WebM/VTT) ; la lecture est déclenchée par l'utilisateur, donc **avec la voix** ; aucune lecture automatique ; bouton « Découvrir le catalogue » sur l'accueil, actif pendant le chargement du média (test avec média retardé de 6 s).
- Contrôles : lecteur natif du navigateur (pause, volume, plein écran, sous-titres, clavier) ; **Fermer la vidéo** et **Échap** ; focus rendu au bouton de lecture ; **transcription** complète sous le film ; si le média ne charge pas : message d'erreur, catalogue et transcription disponibles, bouton « Réessayer ».
- Mouvements réduits : aucune animation propre au composant, aucun démarrage automatique. Ratio 1260/720 conservé du bureau au téléphone (test à 390 px, sans débordement).
- **Statut** : le film est une **présentation** (ni preuve technique ni certification) ; les visuels sont surtout **automobiles** (l'aéronautique et l'industrie sont citées par la voix, pas montrées) ; **résolution reçue 720p** (1080p demandé) ; le déroulement de la génération HeyGen est confirmé par le **média final** inspecté (`01-video-inspection.txt`), pas par l'identifiant de génération (inaccessible). **Version native (iOS/Android)** : lecture intégrée **non implémentée** (aucun module vidéo installé avec Expo SDK 58) ; l'écran natif affiche la transcription et ouvre le fichier ; **non testé sur appareil**.
