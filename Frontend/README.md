# Frontend : les applications dans le navigateur

Deux applications **Expo / React Native** (iOS, Android et web par react-native-web, **un seul code**, aucun HTML ni CSS écrit à la main) et des paquets partagés. Seules exceptions : la connexion web (`packages/auth/src/oidc.web.ts`, redirection du navigateur) et quelques API du navigateur gardées par `Platform.OS === 'web'` (focus clavier, téléchargement d'un fichier).

## Vue d'ensemble
![Boutique](../docs/assets/interfaces/boutique-05-mon-espace.jpg)

**Pourquoi Expo / React Native Web** : **un seul code** pour le navigateur, Android et iOS, des composants et un design (ivoire/jade, thèmes clair et sombre) **partagés** entre la boutique et le back-office, et une adaptation du téléphone (390 px) au grand écran (1440 px). **TanStack Query** gère les lectures (rafraîchissement, cache, états de chargement et d'erreur) ; les types TypeScript sont **générés depuis l'OpenAPI** : l'écran ne peut pas diverger du contrat.

| Application | Port | Pages principales |
|---|---|---|
| **Boutique** (`apps/customer`) | 8081 | accueil, catalogue public FR/EN, fiche produit (+ « Faire réparer »), panier, commande, **Mes commandes** (annulation avant prise en charge), **Mon espace** (livraison en direct), **suivi de commande sur carte**, **Mes réparations** (secteur, équipement, réparateur partenaire), profil, assistant (historique, nouvelle fenêtre) |
| **Back-office** (`apps/admin`) | 8082 | vue d'ensemble, commandes, catalogue (archivage / restauration), logistique, **livraisons en direct**, observabilité, alertes, **réparations**, **réparateurs**, approvisionnements, réceptions, rapports, assistant, espace livreur |

Les menus sont **par rôle** ; un accès direct à une page interdite affiche un refus (et chaque appel est de toute façon revérifié par le serveur). Le logo ReLoop est l'icône d'onglet des deux applications.

## Contenu
| Dossier | Rôle |
|---|---|
| `apps/customer` | **Boutique client** : catalogue, panier, commande, suivi, compte, Mes réparations (formulaire en 3 étapes). Port `8081`. |
| `apps/admin` | **Back-office** : vue d'ensemble, commandes, catalogue, logistique et exemplaires, réparations, approvisionnements, observabilité, assistant. Port `8082`. |
| `packages/design-tokens` | Couleurs (ivoire / jade), espacements, durées d'animation, contrastes WCAG testés. |
| `packages/ui` | Composants partagés (coque de navigation, boutons, cartes, graphiques). |
| `packages/api-client` | Client de l'API (jeton, erreurs typées, idempotence). |
| `packages/auth` | Connexion OIDC (PKCE) partagée. |
| `packages/shared-types` | Types **générés** depuis `Backend/contracts/openapi` (`npm run gen:types`). |

## Lancer les interfaces
Le Backend doit déjà tourner (`python scripts/up.py --backend`).
```powershell
python scripts/up.py --frontend                                # build de production servi sur 8081 et 8082
powershell -ExecutionPolicy Bypass -File .\Frontend\start-dev.ps1    # mode développement (rechargement à chaud), boutique
```

## Organisation d'une application (même forme pour la boutique et le back-office)
Même découpage que le dépôt de référence (`src/` : axiosapi, components, contexte, homeui, loginui, pages, services), adapté à React Native multiplateforme (web, Android, iOS).

```
apps/<customer|admin>/
├── app/                routes Expo Router : un fichier = une route = UNE ligne qui rend une page (+ les _layout)
├── assets/ public/     images, film d'accueil ; page web
└── src/
    ├── api/            ≈ axiosapi : config.ts (adresse de la passerelle) et ApiProvider.tsx (client d'API avec le jeton en mémoire)
    ├── components/     composants réutilisables (carte produit, coque de navigation, assistant, formulaire de réparation…)
    ├── contexte/       états partagés : panier, favoris, assistant, droits du back-office
    ├── homeui/         écran d'accueil (boutique) ou vue d'ensemble (back-office) et ses blocs
    ├── loginui/        retour de connexion Keycloak (AuthCallbackPage)
    ├── pages/          un écran par route : Catalogue, Panier, Commande, Produit, Réparations… (admin : Commandes, Logistique, Réceptions…)
    └── services/       appels à l'API (queries.ts, TanStack Query) et logique pure testée (règles, calculs, actions de l'assistant)
```
Une page ne contient pas d'appel réseau direct : elle passe par `services/queries.ts`. Les tests unitaires (`*.test.ts`) sont à côté du module testé dans `services/`.

## Fonctions ajoutées le 2026-12-18
Français/anglais sur les deux applications (`packages/ui/src/i18n.tsx`, dictionnaires dans `locales/`, préférence appareil + compte), catalogue public et pied de page, profil et préférences (`/account`), **carte de suivi** (`packages/ui/src/map.tsx`, tuiles OpenStreetMap), partage de position du livreur (`/courier`), **chiffre d'affaires mensuel** (`/reports`), menus par rôle. Rapports de recette : `docs/evidence/experience-20261217/`.

## Règles
Jetons en mémoire seulement (jamais en stockage navigateur) ; jamais de secret dans une variable `EXPO_PUBLIC_*` ; un écran sans traitement derrière affiche « Indisponible », jamais de chiffres inventés ; états des composants exposés en `aria-*`.

## Commandes utiles (depuis la racine)
`npm install` · `npm run typecheck` · `npm test` · `npm run export:web -w @reloop/customer -w @reloop/admin` · `npm run e2e`.
