# Runbook — interfaces (Expo SDK 58, React Native 0.88, TypeScript)

Monorepo npm (`workspaces`) : `Frontend/apps/customer` (front-office), `Frontend/apps/admin` (back-office web), `Frontend/packages/{design-tokens,shared-types,api-client,ui,auth}`, `tests/e2e`.
`@reloop/auth` : OIDC (PKCE S256, jetons en mémoire, restauration silencieuse) partagé par les deux applications ; chaque application ne fournit que sa configuration (`configureAuth`).
Versions : Expo SDK 58.0.22, React Native 0.88.1, React 19.3.0, Reanimated 4.7.1, react-native-web 0.21, expo-router 58, TanStack Query 5, TypeScript 6.0.3 (imposé par Expo) — `docs/architecture/versions.md`.
Node ≥ 22.13 (Node 24.9 utilisé). `.npmrc` : `legacy-peer-deps=true` (openapi-typescript annonce TypeScript `^5` en pair ; il fonctionne avec 6.0).

## Installer et vérifier
```bash
npm install
npm test --workspace @reloop/design-tokens --workspace @reloop/api-client    # 16 contrastes WCAG + 9 tests du client d'API
npm run typecheck                                                            # tsc sur les paquets et les applications
npm run gen:types                                                            # régénère Frontend/packages/shared-types/src/api.d.ts depuis l'OpenAPI
```

## Lancer le front-office web
Prérequis : `docker compose --profile core up -d` (gateway 18081, Keycloak 18080).
```bash
npm run export:web --workspace @reloop/customer                  # bundle de production dans Frontend/apps/customer/dist
npx serve -s Frontend/apps/customer/dist -l 8081                          # origine déclarée dans Keycloak ET dans le CORS de la gateway
# développement : npm run web --workspace @reloop/customer       # expo start --web --port 8081
```
Ouvrir `http://localhost:8081`. Comptes de démonstration (synthétiques) : `customer.a` / `customer.b` ; mot de passe = `SEED_USER_PASSWORD` de `.env`.

## Lancer le back-office web
```bash
npm run export:web --workspace @reloop/admin                     # bundle dans Frontend/apps/admin/dist
npx serve -s Frontend/apps/admin/dist -l 8082                             # origine déclarée dans Keycloak (client reloop-admin-web) ET dans le CORS de la gateway
```
Ouvrir `http://localhost:8082`. Comptes de démonstration (synthétiques, mot de passe = `SEED_USER_PASSWORD`) : `admin.demo`, `catalog.demo`, `analyst.demo`, `logistics.demo`, `sales.demo`.
Un compte client (`customer.a`) obtient « Accès refusé » : aucun appel métier n'est émis.

| Page | Contenu réel (API) | Droits d'affichage (l'API les revérifie) |
|---|---|---|
| Vue d'ensemble | commandes / CA payé / panier moyen sur 24 h, 7 j, 30 j, taux de rupture, références faibles, entrepôts > 90 %, **alertes en direct du pipeline** (stock bas, pic de commandes, refus de paiement) et fraîcheur du pipeline | commandes : admin, analyste, logistique, commercial ; stock : admin, catalogue, analyste, logistique |
| Commandes | liste paginée, filtre statut, tri, détail (lignes, historique, Saga), transitions logistiques, création (admin/commercial) | lecture : 4 rôles ; transitions : admin, logistique ; création : admin, commercial |
| Catalogue | recherche, catégorie, état, tri, formulaire dynamique par catégorie, version optimiste, archivage | lecture : tous les rôles internes ; écriture : admin, catalogue |
| Logistique | entrepôts (taux, alerte > 90 %), stock (« sous le seuil »), mouvements, réservations, réception de stock | selon la section ; réception : admin, logistique |
| Observabilité | santé des 5 services via la gateway, disjoncteurs et Sagas ouvertes (admin), état des 4 requêtes du pipeline (signe de vie, compteurs de qualité) ; liens vers Grafana (latence, erreurs, retard Kafka, traces) | pipeline : admin, catalogue, analyste, logistique ; diagnostics : admin |
| Réglages | session, rôles, configuration publique | — ; administration des utilisateurs : « Indisponible » (console Keycloak) |
| Réparations | demandes de tous les clients, propositions expliquées, acceptation / annulation pour le client (admin, commercial), clôture (admin, logistique) ; lecture seule pour l'analyste | lecture : admin, commercial, logistique, analyste |
| Approvisionnements / Assistant | **« Indisponible »** (extensions V2 non implémentées) | — |
| Logistique → Exemplaires | exemplaires par état, réception, contrôle qualité (PASS + grade / FAIL), historique immuable | lecture : admin, catalogue, analyste, logistique ; écriture : admin, logistique |

Limites connues du back-office : les chiffres de la vue d'ensemble sont **calculés côté client** à partir des pages d'API (≤ 5 pages de 100 commandes ; « PARTIEL » affiché au-delà), système de référence ; les alertes et l'état du pipeline viennent d'insights-service (profil `data`) ; 
la suppression d'un brouillon est **refusée par le service** (vérification « déjà commandée » non reliée à orders-service, voir backlog) et l'écran affiche ce refus ; on ne peut pas encore créer un client commercial depuis l'écran de commande.

## Tests de bout en bout (Playwright, Chromium)
```bash
npx playwright install chromium
npm run e2e                  # 49 scénarios (26 client + 23 back-office ; les alertes en direct exigent le profil data) ; lit .env lui-même, crée puis PURGE ses données RL-TST-E2E-*
npm run test:customer -w @reloop/e2e   # ou test:admin
```
Prérequis : les deux applications exportées (`export:web`) ; Playwright sert `Frontend/apps/customer/dist` (8081) et `Frontend/apps/admin/dist` (8082).
Les identifiants de test ne sont jamais écrits dans le code ni affichés : `node --env-file=.env` les expose au processus de test.

## Configuration (variables PUBLIQUES, `Frontend/apps/customer/.env.example`)
| Variable | Rôle |
|---|---|
| `EXPO_PUBLIC_API_URL` | gateway (défaut `http://localhost:18081`) |
| `EXPO_PUBLIC_OIDC_ISSUER` | issuer Keycloak (défaut `http://localhost:18080/realms/reloop`) |
| `EXPO_PUBLIC_OIDC_CLIENT_WEB` / `_MOBILE` | clients publics `reloop-customer-web` / `reloop-customer-mobile` |
Tout ce qui est `EXPO_PUBLIC_*` est embarqué dans l'application : **aucun secret, aucune clé serveur**. Un client public OIDC n'a pas de secret (PKCE).

## Authentification (web)
- Authorization Code + **PKCE S256** par redirection plein écran vers Keycloak ; l'application ne voit jamais le mot de passe. `state` et `code_verifier` ne vivent en `sessionStorage` que le temps de l'aller-retour.
- **Access token et refresh token en mémoire uniquement** (testé : aucun JWT dans `localStorage`/`sessionStorage`). Renouvellement « single-flight », sans boucle ; un refresh refusé met fin à la session localement.
- **Restauration après rechargement** : indicateur non secret + redirection silencieuse `prompt=none` (le cookie de session Keycloak suffit) ; une seule tentative par chargement. Retour sur la page d'origine (chemin interne uniquement : pas de redirection ouverte).
- Déconnexion : fin de session OIDC (`end_session`) + nettoyage local. Annulation de connexion : retour à l'application déconnectée.
- Pas de cookie applicatif : **CSRF sans objet** (jeton Bearer explicite). Pas de BFF (non retenu).
- CORS : la gateway n'autorise que `http://localhost:8081` et `:8082` (`RELOOP_CORS_ORIGINS`), jamais `*`.

## Mobile (Android / iOS) — NON EXÉCUTÉ
Le code natif existe (`src/auth/oidc.ts` : navigateur système, schéma `reloopcustomer://auth/callback`, refresh token dans `expo-secure-store`) mais **n'a jamais été exécuté** : aucun émulateur ni appareil n'est disponible ici.
Points connus avant un essai :
1. Un téléphone ne peut pas appeler `localhost` du PC : mettre l'IP LAN dans `EXPO_PUBLIC_API_URL` et `EXPO_PUBLIC_OIDC_ISSUER`, et dans `KEYCLOAK_PUBLIC_URL` (issuer des jetons).
2. Keycloak pose des cookies `Secure` : la connexion échouera en HTTP sur une IP LAN → **HTTPS local requis** (voir `docs/runbooks/keycloak.md`).
3. Expo Go ne convient pas (le schéma `reloopcustomer://` est enregistré, sans joker) : utiliser un development build.
4. Le client mobile n'a qu'une redirect URI explicite ; l'ajouter côté Keycloak pour tout autre schéma.

## Navigation responsive, favoris, composants (complément design)
Voir [docs/design/responsive-and-motion.md](../design/responsive-and-motion.md). En pratique :
- Coque unique `ResponsiveAppShell` (`Frontend/packages/ui/src/shell.tsx`) pilotée par **une** configuration de menu par application (`Frontend/apps/customer/src/components/navigation.ts`, `NAV` dans `Frontend/apps/admin/src/components/Shell.tsx`) ; mode choisi par la largeur : téléphone < 768, tablette 768–1023, bureau ≥ 1024 (`breakpoints` dans les tokens).
- Boutique : favoris locaux par compte (`Frontend/apps/customer/src/contexte/FavoritesProvider.tsx`), grille adaptative, filtres latéraux (bureau) ou feuille (autres), galerie, barre d'achat fixe sur téléphone (`Frontend/apps/customer/src/components/CatalogUi.tsx`), chronologie de commande.
- Tests : `tests/e2e/specs/customer-responsive.spec.ts` et `admin-responsive.spec.ts` (largeurs 360, 390, 768, 1024, 1440). Captures réelles : `node --env-file=../../.env shots-responsive.mjs <dossier>` (depuis `tests/e2e`).
- Thème Keycloak : `Backend/infrastructure/keycloak/theme/reloop/login/resources/css/reloop.css` (monté en lecture seule dans le conteneur ; rechargement du navigateur suffit).

## Tableau de bord et illustrations (refonte)
- `Frontend/apps/admin/src/services/analytics.ts` : fonctions pures (séries horaires/journalières, indicateurs, variation vs période précédente, répartition, entonnoir, carte de chaleur Europe/Paris), testées (`analytics.test.ts`, 8 tests). Le chiffre d'affaires ne compte que les statuts payés.
- `Frontend/apps/admin/src/homeui/Dashboard.tsx` : page d'accueil du back-office ; toutes les valeurs viennent de l'API (commandes, stock, entrepôts, alertes, état du pipeline) ; une source en échec affiche « Indisponible » pour sa carte seulement.
- `Frontend/packages/ui/src/charts.tsx` (graphiques SVG) et `Frontend/packages/ui/src/art.tsx` (`ProductArt`, `HeroArt`) : partagés par les deux applications ; dépendance `react-native-svg`.
- `Card` cliquable : survol (web) = légère élévation, appui = enfoncement.

## Limites connues
- Le catalogue et les commandes exigent une connexion (l'API répond 401 sans jeton) : un visiteur anonyme ne voit que l'accueil.
- Le panier est local à l'appareil (AsyncStorage) ; ses prix sont une estimation, le serveur recalcule tout à la commande.
- Aucun test avec lecteur d'écran réel ; pas de mode sombre ; Android/iOS jamais exécutés (retour Android, zones sûres, clavier mobile non vérifiés).
