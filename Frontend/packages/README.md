# Frontend/packages/ : code partagé des interfaces (workspaces npm)

| Package | Contenu | Dépend de |
|---|---|---|
| `design-tokens` | couleurs, espacements, rayons, ombres, mouvement, seuils de largeur, libellés de statuts ; tests de contraste WCAG | rien |
| `ui` | composants communs : `Button`, `Card`, `Badge`, états chargement/vide/erreur, coque responsive (`ResponsiveAppShell`), graphiques SVG, illustrations | design-tokens |
| `api-client` | client HTTP/GraphQL typé : en-têtes, corrélation, erreurs normalisées, délais | shared-types |
| `shared-types` | types GÉNÉRÉS depuis `Backend/contracts/openapi` (`npm run gen:types`) : ne pas éditer `api.d.ts` à la main | contracts |
| `auth` | OIDC Authorization Code + PKCE (Keycloak), session en mémoire, refresh | rien |

Règle : un composant n'est ici que s'il est réellement partagé par les deux applications.
