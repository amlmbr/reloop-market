# Frontend/apps/ : interfaces (Expo / React Native, TypeScript)

| Dossier | Public | Rôle | Port web |
|---|---|---|---|
| `customer/` | réparateurs clients | boutique : catalogue, favoris, panier, commande idempotente, suivi, réparations | 8081 |
| `admin/` | équipe interne | back-office : 5 onglets (vue d'ensemble, commandes, catalogue, logistique, observabilité) + réparations, approvisionnements | 8082 |

Chaque application suit la même structure :

```
app/        routes (expo-router) : un fichier = un écran ; _layout.tsx = racine (fournisseurs, coque)
src/        logique propre à l'application : nav.ts (menu unique), queries.ts (lectures API), api.tsx, composants métier
app.json    configuration Expo (schéma d'URL, couleurs web)
.env.example   variables PUBLIQUES (EXPO_PUBLIC_*) : jamais de secret
```

Règles : aucun chiffre écrit à la main (tout vient de l'API ou « Indisponible ») ; jetons en mémoire ; droits d'AFFICHAGE seulement
(le serveur revérifie). Les composants partagés sont dans `../packages/` (dossier `Frontend/packages/`). Lancement et tests : `docs/runbooks/frontend.md`.
