# Frontend : les applications dans le navigateur

Deux applications **Expo / React Native Web** (le même code peut cibler le mobile natif, non exécuté à ce jour) et des paquets partagés.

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

## Lancer le Frontend
Le Backend doit déjà tourner (`Backend/start-backend`).
```powershell
powershell -ExecutionPolicy Bypass -File .\Frontend\start-frontend.ps1        # build de production servi sur 8081 et 8082
powershell -ExecutionPolicy Bypass -File .\Frontend\start-frontend-dev.ps1    # mode développement (rechargement à chaud), boutique
```
```bash
./Frontend/start-frontend.sh
```

## Règles
Jetons en mémoire seulement (jamais en stockage navigateur) ; jamais de secret dans une variable `EXPO_PUBLIC_*` ; un écran sans traitement derrière affiche « Indisponible », jamais de chiffres inventés ; états des composants exposés en `aria-*`.

## Commandes utiles (depuis la racine)
`npm install` · `npm run typecheck` · `npm test` · `npm run export:web -w @reloop/customer -w @reloop/admin` · `npm run e2e`.
