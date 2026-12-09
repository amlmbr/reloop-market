# Direction ivoire / jade : coque partagée, vue d'ensemble de l'atelier, détail d'un dossier

Date : 2026-11-07. Applique la maquette « Vue d'ensemble » au front-office (client) et au back-office, dans cet ordre : coque partagée, détail d'une réparation, tableau de bord atelier. Le formulaire « Nouvelle demande » est décrit dans [repairs-redesign.md](repairs-redesign.md). Captures du rendu réel : `docs/evidence/jade-shell/`. Les chiffres de la maquette (24 commandes, +33 %…) servent **uniquement de référence visuelle** : aucun ne figure dans le code.

## 1. Jetons et composants partagés
| Élément | Décision |
|---|---|
| Palette (`Frontend/packages/design-tokens`) | ivoire `#F8F5EC`, jade `#0F6B4F` (accent), jade foncé `#0B5640`, menthe `#E1F0E7`, contour fin `#D9D4C3` ; la direction « néo-brutaliste violette » est abandonnée partout (jetons, graphiques, illustrations générées). Paires de contraste vérifiées par `contrast.test.ts` (34 tests, dont la barre latérale et les champs de saisie) |
| Barre latérale | jetons `shell` : jade foncé `#0B3D2E`, texte clair, ligne active **menthe** `#BFE8CF` |
| Mouvement | `motion.control` 140 ms (boutons, sélections : 120–160 ms) ; `motion.panel` 220 ms et `motion.drawer` 260 ms (barre latérale, panneaux, graphique : 180–260 ms) ; test automatique des plages |
| `Button`, `Card`, champs | bordures fines, plus d'ombre décalée, survol/appui jade ; états exposés en `aria-*` (react-native-web 0.21 ignore `accessibilityState`) ; anneau de focus **clavier seulement** (`focus.ts`, équivalent de `:focus-visible`) |

## 2. Coque (`Frontend/packages/ui/src/shell.tsx`)
- **Barre latérale jade foncé** : marque + sous-titre (« Espace atelier » / « Boutique et réparations »), **groupes** de navigation (`NavItem.group` : Opérations / Pilotage côté back-office ; Boutique / Mon espace / Compte côté client). Les destinations et leurs droits ne changent pas : les écrans continuent d'afficher « droit insuffisant » ; la configuration `NAV` reste unique pour barre latérale, rail, barre inférieure et tiroir.
- **Indicateur actif** : un seul bloc menthe derrière la rubrique active, qui **glisse** (220 ms) quand la route change ; instantané si le mouvement est réduit.
- **Réduction en rail** (72 px, largeur animée 220 ms) : les titres de groupe deviennent des filets ; chaque rubrique garde son nom accessible et affiche une **infobulle** au survol **et** au focus clavier (`role="tooltip"`). La tablette utilise le même rail.
- **En-tête** ivoire : fil d'Ariane « groupe / page » (bureau), recherche en pilule, cloche d'alertes réelle, **menu du compte** (initiales ; `aria-haspopup="menu"`, `aria-expanded` ; le focus entre dans le menu, Échap ou un clic extérieur le ferme, le focus revient au bouton).
- **Téléphone** : burger en haut, barre inférieure ivoire (rubrique active en menthe), tiroir jade foncé (focus piégé, Échap, arrière-plan inerte, retour du focus au burger).

## 3. Vue d'ensemble de l'atelier (`Frontend/apps/admin/src/homeui/Dashboard.tsx`, `overviewBlocks.tsx`, `overview.ts`)
Composition : **indicateurs** (Commandes, Chiffre d'affaires payé, Réparations ouvertes, Alertes de stock) → **graphique des commandes à côté de « À traiter »** → **Derniers dossiers** → « Analyse détaillée » (panier moyen, taux de rupture, répartition, entonnoir, affluence, entrepôts, alertes en direct, correspondances, pipeline : blocs d'origine conservés).

| Bloc | Source (API réelle) | Dépend de la période ? |
|---|---|---|
| Commandes, CA payé, graphique, répartition, entonnoir, affluence | `GET /v1/orders` (lecture paginée, 2 × la période pour la comparaison) | **oui** |
| Derniers dossiers | `GET /v1/repairs` (100 dossiers les plus récemment créés), filtrés sur la **dernière mise à jour** dans la période | **oui** |
| Paiements refusés (« À traiter ») | commandes `PAYMENT_FAILED` dans la fenêtre affichée (mêmes bornes exactes que le lien Commandes) | **oui** |
| Réparations ouvertes, dossiers à décider / sans correspondance / à relancer | `GET /v1/repairs?status=…` (un `total` par statut : exact quel que soit le volume) | non (état actuel, dit à l'écran) |
| Alertes de stock, entrepôts proches de la saturation | `GET /v1/inventory`, `GET /v1/warehouses` | non (état actuel) |

- **Période et fraîcheur** : sélecteur 24 h / 7 j / 30 j ; ligne « Période : … du … au … » et barre de fraîcheur (heure de lecture, bornes, rythme d'actualisation 30 s, « Actualisation en cours… » annoncée poliment). Les indicateurs, le compte des paiements refusés et le lien « Voir les commandes » utilisent la **même fenêtre glissante demi-ouverte [début, fin[** ; le lien transmet ses bornes exactes (`/orders?from=…&to=…`, ISO UTC) que la page Commandes applique après validation et annonce (« Fenêtre du tableau de bord… ») : une commande créée exactement au début est comptée, exactement à la fin elle ne l'est pas, comme `created_at >= from AND created_at < to` côté API (testé aux bornes, y compris avec une horloge figée).
- **Trois états distincts** (fonction pure `classifyBlock`, testée) : **zéro** (la source répond, la grandeur vaut 0 : « 0 » + texte, p. ex. « Aucune référence sous son seuil »), **période sans données** (« — » + pastille « Période sans données » + bornes + bouton « Élargir à 30 jours »), **service indisponible** (« Indisponible » + cause + « Réessayer » ; **jamais** un zéro ; le bloc « À traiter » signale la source manquante au lieu de dire « rien à traiter »). Droit absent : texte « Réservé… ».
- **Liens vers les vues filtrées** (table testée) : paiements → `/orders?status=PAYMENT_FAILED&from=…&to=…` ; stock → `/logistics?section=stock&low=1` (ajout de ces paramètres, revalidés contre la liste fermée) ; dossiers → `/repairs?status=MATCHED|NO_MATCH|SUBMITTED` ; dossier récent → `/repairs?open=<id>` ; entrepôts → `/logistics?section=warehouses`.
- **Animations** : squelette avant le premier chargement ; les cartes arrivent **une fois** (fondu + glissement 220 ms, décalés de 60 ms) ; au changement de période, la place du graphique est conservée (`minHeight`), l'ancienne vue reste atténuée et le nouveau tracé apparaît en fondu court ; une actualisation en arrière-plan ne relance aucune animation d'arrivée (vérifié par le journal des animations CSS). Mouvement réduit : aucune animation.

## 4. Détail d'un dossier et cartes de proposition
- `ProposalCard` : nom en serif et **prix** en grand, pastille **« Compatibilité vérifiée »** (ou « documentée, non validée »), « Exemplaire contrôlé · Grade A », score, statut, et **action de réservation** pleine largeur avec la mention « La pièce n'est réservée qu'après votre accord ». Les raisons du score (critères, points, avertissements) sont dans le volet **« Pourquoi cette pièce ? »**, fermé par défaut (`aria-expanded`).
- **Pièces complémentaires** : chacune porte le libellé **« Géré par l'atelier »** ; le texte précise que la recherche et la réservation actuelles portent sur la pièce principale et que le calcul de couverture multi-pièces relève du plan d'achats A5 ; la couverture n'est pas visible côté client (« Indisponible »). Les extensions multi-pièces d'A3, de la réservation et d'A9 restent des chantiers séparés.
- **Réservation envoyée une seule fois** : verrou local (client et back-office) + clé d'idempotence par proposition ; vérifié par un double clic réel (une requête `POST …/accept`, une pièce réservée).

## 5. Limites et non vérifié
- **Navigateurs et plateformes réellement testés** : Chromium (celui de Playwright) sous Windows 11, rendu web exporté (`expo export`). **Non testés** : Firefox, Safari/WebKit, Android, iOS, lecteur d'écran réel, clavier à l'écran d'un vrai téléphone. Le collage du bas de page reste du `position: sticky` (web).
- Les autres écrans (catalogue, commandes, logistique, assistant…) reçoivent les nouveaux jetons et composants mais **leur composition n'a pas été refaite** ; quelques contours épais hérités subsistent (jade foncé désormais).
- « Derniers dossiers » est calculé parmi les 100 dossiers les plus récemment créés (la liste de l'API est triée par création).
- Mobile : l'en-tête est compact (sous-titre masqué, période sur une ligne, détail de fraîcheur replié) ; la carte « À traiter » épouse son contenu (plus de hauteur imposée).
- La liste « À traiter » n'invente aucune alerte : elle reflète stock, paiements, entrepôts et dossiers lus dans les API ; les alertes temps réel du pipeline restent dans « Analyse détaillée ».
