# Références de design et choix d'interface

> **Mise à jour 2026-11-06** : la direction graphique « sobre, accent teal » décrite plus bas est **remplacée** par le complément « design moderne, responsive et animé »
> (néo-brutalisme maîtrisé, dégradés violet → teal, cartes arrondies). La description à jour (tokens, navigation, composants, animations, écarts) est dans
> [responsive-and-motion.md](responsive-and-motion.md) ; l'analyse des références et la situation de REA sont dans [reference-analysis.md](reference-analysis.md).
> Les sections ci-dessous gardent l'historique ; là où elles décrivent la palette teal, c'est le nouveau document qui fait foi.

> Les interfaces ReLoop sont une **création originale**. Aucune marque, image ni composant tiers n'est copié. Ce document dit ce qui a
> réellement été inspecté, ce qui a été retenu, et la provenance de chaque ressource visuelle.

## Références réellement inspectées
| Référence | Ce qui a été fait | Licence | Usage |
|---|---|---|---|
| **REA** (`github.com/morluto/rea`, README lu le 2026-11-03) | lecture du README et de la licence | MIT | **Non utilisé.** C'est une boîte à outils de rétro-ingénierie pour agents (serveur MCP), pas une bibliothèque d'interface. Aucune analyse de produit tiers n'a été faite, aucune installation, aucune modification de configuration globale. |
| Documentation Expo SDK 58 (`docs.expo.dev`) | versions : React Native 0.88, React 19.3.0, Node ≥ 22.13 | — | choix des versions (voir `docs/architecture/versions.md`) |
| Principes WCAG 2.1 AA (contraste 4,5:1 texte, 3:1 composants, cibles tactiles, focus visible) | traduits en tests automatiques | — | `Frontend/packages/design-tokens/src/contrast.test.ts` |

Aucun site tiers n'a été capturé ou reproduit : les écrans sont dessinés à partir du besoin métier (réparateurs professionnels, précision, économie circulaire).

### Refonte visuelle (tableau de bord, illustrations) — demande « style des plateformes connues »
Le tableau de bord du back-office suit des **conventions publiques et génériques** des consoles d'analyse (cartes d'indicateurs avec variation sur la période précédente,
courbe/barres avec bascule commandes ↔ chiffre d'affaires, répartition par statut, entonnoir, carte de chaleur jour × heure, état du pipeline de données), et la boutique
celles des vitrines marchandes (héros illustré, bandeau de confiance, cartes catégories, cartes qui se soulèvent au survol). **Rien n'a été copié** : ni marque, ni code, ni image,
ni feuille de style d'un produit tiers. La « rétro-ingénierie de dépôts » demandée n'a **pas** été faite : aucun dépôt privé ni produit propriétaire n'a été analysé (hors cadre et sans autorisation) ;
seuls des motifs d'interface largement documentés ont servi d'inspiration. Les graphiques sont écrits ici (SVG via `react-native-svg`, `Frontend/packages/ui/src/charts.tsx`).

## Principes retenus
1. **Sobriété et lisibilité** : fond clair gris-vert, texte quasi noir, un seul accent teal ; hiérarchie par la taille et le poids, pas par la couleur.
2. **Le sens n'est jamais porté par la couleur seule** : chaque statut est un badge avec libellé texte ET couleurs de fond/texte assorties.
3. **Aucune donnée inventée** : un écran sans traitement derrière affiche « Indisponible » avec la raison (ex. demandes de réparation), jamais des chiffres plausibles.
4. **Transparence sur l'incertain** : le total du panier est une « estimation », le paiement est « simulé », les visuels sont « indicatifs », un timeout n'est pas un refus.
5. **Un état pour chaque cas** : chargement (squelettes), vide, erreur avec nouvelle tentative explicite et référence de corrélation, hors-ligne/timeout.

## Design tokens (`Frontend/packages/design-tokens`)
Couleurs (`ink`, `inkMuted`, `bg`, `surface`, `accent`, …), couleurs de statut (fg + bg), typographie, espacements (échelle de 4 px), rayons, ombres, durées d'animation,
libellés de statuts de commande et de catégories (source unique pour les deux applications).
Test de contraste : 16 paires (texte courant ≥ 4,5:1, anneau de focus ≥ 3:1) — tous passent.

## Composants (`Frontend/packages/ui`) — uniquement ce qui est réellement partagé
`Screen`, `Text`, `Button` (focus visible, état de chargement, cible ≥ 44 px), `Card`, `Badge`, `OrderStatusBadge`, `TextField`, `Skeleton`/`LoadingList`, `EmptyState`, `ErrorState`, `Unavailable`, `Notice`, `formatMoney` (centimes → euros, fr-FR), `formatDateTime` (UTC → Europe/Paris).

## Animations (React Native Reanimated 4.7.1, compatible Expo SDK 58)
| Où | Effet | Utilité | Réduction des animations |
|---|---|---|---|
| Ajout au panier | légère impulsion du bouton + message en fondu | confirmer l'action | supprimée (`useReducedMotion`) ; le message reste |
| Squelettes de chargement | pulsation d'opacité | indiquer qu'un contenu arrive | immobiles |
| Messages (`Notice`) | fondu + léger décalage | attirer l'œil sans bloquer | apparition instantanée |
Aucune animation ne bloque une action ni ne masque un état ; pas d'effet décoratif gratuit.

## Ressources visuelles et provenance
| Ressource | Origine | Licence |
|---|---|---|
| Logo / mot-symbole ReLoop (`Backend/infrastructure/keycloak/theme/reloop/login/resources/img/reloop-logo.svg`) | dessiné pour ce projet | propriété du projet |
| Visuels de produits et héros d'accueil | **illustrations SVG générées** par le code (`Frontend/packages/ui/src/art.tsx`, une forme par catégorie : pompe, carte, moteur, capteur, accessoire ; teinte déterministe par produit), signalées « Visuel indicatif » ; les métadonnées d'image du catalogue portent `is_placeholder = true` | propriété du projet |
| Icônes d'onglets | `@expo/vector-icons` (Ionicons) | MIT |
| Polices | police système (aucune police embarquée) | — |
Aucune photographie de pièce n'est fournie : le catalogue est synthétique. Remplacer les illustrations par de vraies photos ne demande que de changer `ProductArt`.

## Accessibilité (vérifié)
Rôles et libellés (`accessibilityRole`, `accessibilityLabel`), régions live pour les erreurs et confirmations, focus clavier visible (contrôlé par test : anneau plein de 3 px), activation par Entrée,
contrastes testés, affichage sans défilement horizontal en mobile (375 px), tablette (768 px) et bureau (1280 px), réduction des animations respectée.
**Non vérifié** : lecteur d'écran réel (VoiceOver / TalkBack / NVDA) — les attributs sont posés mais aucun test avec un lecteur n'a été fait.
