# Direction artistique ReLoop Market — première tranche (2026-11-23)

Portée de cette tranche : **accueil**, **cartes produit**, **fiche produit** (boutique) et **tableau Produits** (back-office). Les autres écrans (vue d'ensemble, commandes, réparations, logistique…) reprennent les jetons communs mais n'ont pas été recomposés : ils sont hors de cette tranche.
Méthode : voir [README](README.md) (procédure en huit étapes), [direction-artistique.md](direction-artistique.md) et [recette-visuelle.md](recette-visuelle.md). Les chemins du skill ont été adaptés à la structure réelle (`Frontend/apps/{customer,admin}`, `Frontend/packages/{ui,design-tokens,shared-types,api-client}`, `Backend/…`) : aucune seconde arborescence n'a été créée.
Captures « avant » : `docs/evidence/design-20261123/avant/` (1440 et 390 px). Captures « après » : `docs/evidence/design-20261123/apres/` (320, 390, 768, 1440, 1920 px). Mesures : `docs/evidence/design-20261123/mesures.{txt,json}`.

## 1. Choix graphiques (esthétique, pas norme)
| Élément | Choix | Où |
|---|---|---|
| Base | ivoire (`bg`) + jade profond (`gradients.hero`) ; menthe en secondaire ; ambre/corail en accents thermiques | `packages/design-tokens/src/index.ts` |
| Dégradé thermique | jade → menthe → ambre, **réservé à l'accueil** (bandeau, zone du film). Décor : jamais un indicateur de stock, de température ou d'alerte | `ThermalSurface` (`packages/ui/src/effects.tsx (React Native pur)`) |
| Verre strié | cadre du film : stries verticales, surface **quasi opaque** (90 % de `--rl-surface`) ; texte et commandes restent sur fond stable | `FlutedGlass` |
| Reflets | « caustiques » **statiques**, localisés dans la zone thermique du bandeau, `aria-hidden`, jamais sur texte, prix, tableau ou formulaire | `Caustics` |
| Trame technique | grille de plan industriel, uniquement derrière l'entrée par secteur ; aucun trait n'est une cote ni un dessin réel | `BlueprintGrid` |
| Photographie | photographies réelles seulement (voir §3) ; cartes 4:3, galerie à ratio natif, film 16:9 ; `object-fit: contain` (ni rognage ni déformation) | `ProductPhoto` (`photo.tsx (React Native pur)`) |
| Typographie | deux familles au plus (pile système + Georgia pour les titres de proposition déjà existants) ; les `<span>`/`<summary>` bruts héritent maintenant de la pile système (défaut corrigé : ils s'affichaient en Times) | `photo.tsx (React Native pur)`, `HomeVideo.web.tsx` |
| Espacement | échelle 4/8 existante (`spacing`) | tokens |
| Mouvement | aucun effet n'est animé (donc rien à supprimer en « réduire les animations ») ; la lecture du film ne démarre qu'au clic | — |

Dégradation : sans `backdrop-filter`, avec `prefers-reduced-transparency` ou en contraste forcé, le verre devient opaque ; en contraste forcé les reflets et la trame disparaissent. **Mobile natif** : les composants d'effets ont un repli uni (`effects.tsx`) et `ProductPhoto` affiche « Photo indisponible sur mobile natif » — **non testé sur appareil**.

## 2. Ce que montre chaque écran
- **Accueil** (`apps/customer/src/homeui/HomePage.tsx`) : panneau jade opaque (texte blanc, recherche, accès catalogue / connexion) + une photographie (connecteur circulaire) sur la zone thermique, légendée « photo illustrative d'une famille de pièces, pas une référence du catalogue » ; film de 30 s dans un cadre en verre strié ; trois entrées par secteur sur trame technique, avec photo illustrative légendée et **nombre réel de références** lu dans le catalogue (affiché seulement une fois connecté) ; familles de pièces (simples filtres, plus d'illustration dessinée) ; dernières références ; engagements ; demandes de réparation.
- **Carte produit** (`catalog-ui.tsx`, `ProductCard`) : photo 4:3 avec pastille « Photo illustrative » ou panneau « Photo indisponible » ; jamais l'image d'une autre référence.
- **Fiche produit** (`ProductGallery`) : photo à ratio natif, zoom (dialogue : focus piégé, Échap, retour du focus au bouton), vignettes, légende de provenance (crédit, licence, lien vers la page d'origine), mention « photo du modèle exact indisponible ».
- **Tableau Produits** (`apps/admin/src/pages/CatalogPage.tsx`) : vignette réelle ou « Photo indisponible », détail dépliable qui nomme la nature de chaque photo (famille / modèle / exemplaire) ; structure ARIA table/ligne/cellule/en-tête de colonne corrigée.

## 3. Photographies : provenance et niveaux de représentation
Trois niveaux : **exemplaire** (photo de l'unité vendue), **modèle exact**, **famille** (illustration d'une famille de pièces). Les 10 photos retenues sont toutes de niveau **famille** (ou éditorial), aucune n'est une photo de l'exemplaire ni du modèle exact : elles sont donc toujours présentées comme « photo illustrative » et n'attestent ni compatibilité, ni état, ni certification. Quand aucune photo autorisée n'existe, l'écran affiche « Photo indisponible » (pas de substitut, pas d'image générée, pas de filigrane retiré).
Sources, auteurs, licences, date de récupération : `docs/assets/photo-manifest.csv` et `docs/assets/README.md`. Chaque photo affichée porte son crédit et un lien vers sa page d'origine. 23 des 47 références sectorielles reçoivent une photo de famille (règles `Backend/data/database/seeds/photos.py`) ; **24 n'en ont pas** et affichent « Photo indisponible ».
Variantes : AVIF / WebP / JPEG à 480, 960 et 1600 px (`scripts/photos_build.py`), `<picture>` + `srcset`, `width`/`height` réservés, `loading="eager"` + priorité haute pour la photo du premier écran seulement.

## 4. Mesures et limites de preuve (laboratoire uniquement)
Détail et valeurs : `docs/evidence/design-20261123/mesures.txt`. **Ce sont des mesures de laboratoire, sur la machine de développement, sans limitation réseau ni processeur ; elles ne sont pas des données de terrain.**
- **Contraste sur fonds composés** (pixels échantillonnés du rendu réel, texte masqué, pire cas) : légende de la photo d'accueil 12,13:1 ; texte blanc du bandeau 10,25:1 ; pastille « Photo illustrative » 16,27:1 ; titre du cadre en verre strié 11,80:1 (seuil 4,5:1). Mesuré en **thème clair, bureau 1440 px** seulement.
- **axe-core 4.10.2** (WCAG 2.0/2.1/2.2 A et AA, sous-ensemble **automatisable**) : 0 violation sur l'accueil (déconnecté/connecté), le catalogue, la fiche et le tableau Produits à 390 et 1440 px après correction (voir §5), accueil clair et sombre couvert par un test. axe signale en « à vérifier » le contraste des textes posés sur dégradé/photo et 31 `aria-prohibited-attr` (libellés ARIA sur des `div` sans rôle) : ce sont des **points non tranchés**, pas des succès.
- **Cibles tactiles** : aucune cible interactive < 24 px (WCAG 2.5.8) sur les écrans mesurés ; 1 à 4 cibles par écran entre 24 et 44 px (confort non atteint pour celles-ci).
- **Web Vitals de laboratoire** (accueil déconnecté, cache vide, 3 passes par largeur) : LCP 530–830 ms ; CLS 0,006 (1440) et 0,012 (390) ; poids des photographies au premier chargement 66 Ko (1440) / 49 Ko (390), AVIF, plus l’affiche du film (40 Ko, JPEG) ; **aucune requête vidéo avant le clic**. **INP non mesuré** (exige des interactions réelles). Pas de mesure « avant » du LCP/CLS : l'ancienne version n'a pas été rejouée avec cet outil — la comparaison avant/après porte sur les captures, pas sur ces chiffres.
- **Clavier / lecteur d'écran** : parcours clavier couvert par des tests (zoom, tiroir, filtres) ; **aucun test avec un lecteur d'écran réel**.
- **Navigateur** : Chromium (Playwright) seulement ; Firefox et Safari non testés ; mobile natif non testé.

## 5. Défauts trouvés et corrigés pendant la vérification
| Constat | Cause | Correction |
|---|---|---|
| Entrée de secteur débordant à 390 px | `flexBasis` fixe > largeur disponible | colonne unique sous 1200 px, `minWidth: 0` |
| Pastille « Photo illustrative » en Times | `<span>` bruts sans police | pile système explicite |
| Boutons citron illisibles en thème sombre (contraste 1,03:1) | texte `ink` devient clair en sombre alors que le citron reste clair | texte `lightColors.ink` fixe sur `highlight` (bouton + bouton de lecture du film) |
| axe : barre inférieure `role=tablist` sans onglets | rôle inadapté | `role=navigation` + libellé |
| axe : options de filtre `role=radio` sans `aria-checked` | état non exposé | `aria-checked` |
| axe : tableau Produits sans cellules ni en-têtes de colonne | `Card` et actions entre `table` et `row` | lignes/cellules explicites, `columnheader` |

## 6. Limites restantes
Photos : niveau famille uniquement (pas d'exemplaire ni de modèle exact), 24 références sans photo ; crédit RL-PH-02 avec un point final résiduel dans le manifeste ; RL-PH-10 (éditoriale) embarquée mais non affichée. Films 720p. Autres écrans non refondus. Mesures « avant » de performance absentes. Mobile natif, lecteur d'écran, Firefox/Safari non testés. Contraste mesuré en thème clair seulement sur fonds composés.
