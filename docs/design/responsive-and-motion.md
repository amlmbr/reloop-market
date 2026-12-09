# Direction visuelle, navigation responsive et animations

Ce document remplace la direction « sobre, accent teal » du premier jet (`references.md` en garde l'historique). Le domaine métier, les services, l'authentification Keycloak
et les contrats API ne changent pas : seules les interfaces (`Frontend/apps/customer`, `Frontend/apps/admin`, `Frontend/packages/design-tokens`, `Frontend/packages/ui`) et le thème de connexion Keycloak sont touchés.

## 1. Direction visuelle
Style hybride choisi par la demande (non présenté comme un style historique unique) :
- **néo-brutalisme maîtrisé** : contours nets (2 px, `#172033`), titres affirmés, ombre décalée **réservée aux boutons pleins** (principal, danger, citron) — pas aux cartes ni aux boutons secondaires ;
- **dégradés** : violet → teal foncé, uniquement dans le héros d'accueil (SVG) et la bande du thème Keycloak ; texte blanc dessus, contraste testé aux deux extrémités ;
- **cartes arrondies** (rayons 12–20), images cadrées, hiérarchie par la taille et le poids ;
- **micro-animations utiles** (voir §5), aucune animation permanente.
Univers conservé : réparation professionnelle, pièces techniques, circularité (pas de codes de boutique de mode ou de cosmétique).
Front-office expressif ; back-office : même identité, moins d'effets (filtres plats, graphiques sobres).

## 2. Tokens (`Frontend/packages/design-tokens/src/index.ts`)
| Famille | Valeurs |
|---|---|
| Couleurs | fond `#F7F8FC`, surface `#FFFFFF`, encre/contours `#172033`, texte secondaire `#566176`, accent `#6D4AFF`, accent texte `#4B2BD6`, secondaire teal `#13BFA6` (décor) / `#0B6B5E` (texte), citron `#DFFF70` (surlignage, texte encre dessus) |
| Statuts | succès, avertissement, erreur, information, neutre : toujours un libellé texte **et** un symbole (✓ ✕ !) dans la chronologie ; jamais la couleur seule |
| Espacements | 4, 8, 12, 16, 24, 32, 48 |
| Rayons | 8, 12, 16, 20, pastille |
| Bordures / icônes / couches | 1 et 2 px ; 16 à 32 ; échelle `zIndex` (barre, voile, tiroir, feuille, message) |
| Largeurs | contenu 1120, barre latérale 248 (rail 72), tiroir 304, barre du haut 60 |
| Mouvement | pression 120 ms, favori 180 ms, tiroir/feuille 260 ms, page 220 ms ; courbes `standard` `emphasized` `exit` |
| Seuils | **téléphone < 768, tablette 768–1023, bureau ≥ 1024** (`breakpointFor`, testé) |
| Typographie | police système (aucune licence à vérifier, caractères français garantis) ; chiffres tabulaires pour prix et compteurs |

**Contrastes** : 27 tests (`Frontend/packages/design-tokens/src/contrast.test.ts`) — texte courant ≥ 4,5:1 sur toutes les paires utilisées (dont texte blanc sur les deux extrémités des dégradés, bouton désactivé, teal texte, encre sur citron), anneau de focus et contour fort ≥ 3:1.
Corrections faites en suivant le sujet (« les accents ne garantissent pas le contraste ») : le teal `#13BFA6` **n'est jamais utilisé comme texte** ; le bouton désactivé a ses propres couleurs (et non une simple baisse d'opacité).

## 3. Navigation responsive
Le mode suit la **largeur disponible**, pas l'appareil : un navigateur PC réduit passe en mode compact (vérifié).
| Largeur | Disposition |
|---|---|
| Bureau ≥ 1024 | barre latérale persistante (248, réductible en rail 72, bouton libellé) : logo, navigation principale, « autres rubriques », profil et déconnexion en bas ; barre du haut (titre, recherche, compte, cloche d'alertes en back-office) ; **aucune barre inférieure** |
| Tablette 768–1023 | rail d'icônes + burger vers un tiroir (rubriques secondaires, profil, déconnexion) ; pas de barre inférieure en double |
| Téléphone < 768 | barre du haut compacte (burger ou retour, titre, recherche) + **barre inférieure fixe de 5 destinations** respectant les zones sûres + tiroir pour le reste |

**Une seule configuration de menu par application** (`Frontend/apps/customer/src/components/navigation.ts`, `NAV` dans `Frontend/apps/admin/src/components/Shell.tsx`) alimente barre latérale, rail, barre inférieure et tiroir.
- Boutique, barre inférieure : Boutique, Favoris, Panier (badge réel = nombre d'articles), **Mes réparations** (déjà développé : pas de route vide), Profil. Dans le tiroir : Catalogue, Mes commandes, Aide.
- Back-office, barre inférieure : Vue, Commandes, Catalogue, Stock, Santé (noms accessibles complets : « Vue d'ensemble », « Logistique », « Observabilité »). Tiroir : Réparations, Approvisionnements, Assistant, Réglages, déconnexion.
- Les extensions non développées (Approvisionnements, Assistant) restent visibles mais portent la mention **« Non disponible »** ; leurs écrans expliquent pourquoi.
- Le tiroir ne duplique pas les destinations déjà visibles dans la barre inférieure.

**Tiroir** (`NavigationDrawer`) : glissement latéral + fond atténué ; fermeture par bouton, clic sur le fond, **Échap** (web) et retour Android (`BackHandler`, branché mais **non exécuté sur Android**) ; le focus entre dans le tiroir et revient au bouton burger ; Tab reste piégé dedans ; l'arrière-plan est inerte (attribut `inert`).

## 4. Composants
| Composant demandé | Implémentation | Partagé ? |
|---|---|---|
| ResponsiveAppShell, DesktopSidebar, CompactNavigationRail, MobileBottomBar, NavigationDrawer, TopBar | `Frontend/packages/ui/src/shell.tsx` | oui (les deux apps) |
| AccessibleDialog | `Frontend/packages/ui/src/dialog.tsx` (feuille en bas sur téléphone, boîte centrée ailleurs) | oui |
| OrderStatusTimeline | `Frontend/packages/ui/src/timeline.tsx` | oui |
| StatusBadge, EmptyState, ErrorState, LoadingSkeleton | existants (`Badge`/`OrderStatusBadge`, `EmptyState`, `ErrorState`, `Skeleton`/`LoadingList`) — **noms conservés, non renommés** | oui |
| CollapsibleFilters (ajout) | `Frontend/packages/ui/src/filters.tsx` : filtres repliés derrière « Filtres (n) » sur téléphone (back-office) | oui |
| ProductCard, ProductGallery, ProductFilters, StickyPurchaseBar | `Frontend/apps/customer/src/components/CatalogUi.tsx` | boutique seulement |
| CartLine | **non extrait** : les lignes de panier restent dans `cart.tsx` | — |
| ResponsiveDataList | **non implémenté** : les listes du back-office sont déjà des cartes empilables ; aucun tableau irréductible n'a été créé | — |
Aucun module `.web.tsx` n'a été nécessaire ; les rares API web (`inert`, focus, transitions CSS) sont gardées par `Platform.OS === 'web'`.
`expo-linear-gradient` n'a pas été ajouté : les dégradés sont des SVG (`react-native-svg`, déjà présent). Gesture Handler non ajouté : aucun geste personnalisé n'est nécessaire (le carrousel utilise le défilement natif paginé).

## 5. Animations (tokens `motion`) et réduction du mouvement
| Où | Effet | Durée |
|---|---|---|
| Boutons pleins | enfoncement dans l'ombre à l'appui | 120 ms |
| Cartes cliquables (web) | élévation + contour au survol | 160 ms |
| Favori | cœur plein + petit rebond **après** l'écriture locale | 180 ms |
| Badge du panier / favoris | rebond quand le nombre **augmente** | 180 ms |
| Tiroir, feuille de filtres | glissement + voile | 260 ms |
| Messages (`Notice`) | fondu + léger décalage | 220 ms |
| Squelettes | pulsation d'opacité | — |
Aucun mouvement permanent sur le héros, aucun carrousel automatique, aucun retour de succès avant la réponse (l'ajout au panier est local ; la commande attend le serveur), aucun délai artificiel.
`useReducedMotion` supprime les animations (durée 0) ; l'état final reste identique. Les KPI affichent directement leur valeur réelle (pas de compteur animé).

## 6. Favoris
Ajout UX (hors exigences du sujet). **Persistance locale** (AsyncStorage) rangée par compte (`sub` Keycloak, ou « anon »), uniquement des identifiants de produit ; liste dédiée relue à l'API (nom, prix, disponibilité actuels), produit retiré signalé, état vide.
**Non implémenté** : persistance **serveur** par client (le sujet « privilégie » le serveur pour un client connecté) : elle demanderait un endpoint, des droits et des tests côté service ; la liste reste donc propre à l'appareil et au navigateur.

## 7. Écarts assumés par rapport au complément
- **Checkout** : « coordonnées » et « livraison » ne sont **pas** collectées (le service de commandes n'accepte que des lignes d'articles) ; l'écran le dit au lieu d'afficher un formulaire sans effet. Récapitulatif, paiement **simulé** et CTA avec montant sont en place.
- **Images** : le catalogue ne contient que des placeholders ; la galerie montre 3 illustrations générées par produit, annoncées « Visuel indicatif ». Pas de photos.
- **Recherche du back-office** : elle ouvre le catalogue filtré (pas de recherche globale multi-objets).
- **Thème Keycloak** : habillage seul (couleurs, contours, focus, mobile) ; les textes restent en anglais (réglage de langue du realm non modifié).
- **Natif** : Android/iOS non exécutés (aucun émulateur) ; le retour Android, les zones sûres et le clavier mobile ne sont donc pas vérifiés. Aucun test avec lecteur d'écran réel.
- Mise à jour de `Tabs` → `Slot` dans `Frontend/apps/customer/app/(tabs)/_layout.tsx` : la navigation visible est dans la coque ; un seul écran du groupe est monté à la fois (les filtres d'un écran ne sont pas conservés quand on change d'onglet, mais ils le sont lors d'un redimensionnement).
