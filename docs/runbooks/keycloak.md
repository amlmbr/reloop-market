# Runbook — Keycloak (identité, OIDC)

Keycloak 26.8.1 (`quay.io/keycloak/keycloak:26.8.1`), mode **développement** (`start-dev`, HTTP). Ce n'est pas une configuration de production.
Base PostgreSQL dédiée `keycloak` (rôle `keycloak`) ; tables créées par Keycloak, jamais par Flyway, jamais lues par nos services.

Guide pas à pas (console, identifiants, rôles, jetons, `/v1/auth/*`) : [Backend/services/auth-service/README.md](../../Backend/services/auth-service/README.md).

## Démarrer
```bash
python scripts/setup.py                      # génère/complète .env (secrets Keycloak inclus)
docker compose --profile core up -d keycloak # importe le realm au premier démarrage
```
Console d'administration : `http://localhost:18080` (compte bootstrap `KEYCLOAK_ADMIN_USER` / `KEYCLOAK_ADMIN_PASSWORD` de `.env`).
Découverte OIDC : `http://localhost:18080/realms/reloop/.well-known/openid-configuration`.

## Realm `reloop` (Backend/infrastructure/keycloak/realm/reloop-realm.json)
- Rôles : `admin`, `catalog_manager`, `analyst`, `logistics`, `sales`, `customer`, `service_account`. Rôle par défaut d'un utilisateur inscrit : **`customer` seul**.
- Clients publics (Authorization Code + **PKCE S256**, password grant et Implicit désactivés, redirect URIs explicites sans joker) :
  `reloop-customer-mobile` (`reloopcustomer://auth/callback`), `reloop-customer-web` (`http://localhost:8081/auth/callback`),
  `reloop-admin-web` (`http://localhost:8082/auth/callback`).
- Client confidentiel `reloop-orders-service` (Client Credentials, jeton de 5 min, rôle `service_account`).
- Access token : 15 min, audience `reloop-api`, claim `roles` (liste plate). **Ni email ni profil** dans l'access token (nom d'utilisateur dans l'ID token / userinfo seulement).
- Rotation des refresh tokens : un refresh token ne sert qu'une fois (testé).
- Comptes de démonstration (synthétiques) : `admin.demo`, `catalog.demo`, `analyst.demo`, `logistics.demo`, `sales.demo`, `customer.a`, `customer.b` ;
  mot de passe commun = `SEED_USER_PASSWORD` de `.env` (jamais dans le dépôt, substitué `${...}` à l'import). `customer.a/b` ont des `sub` fixes
  liés à `orders.customers` 1 et 2 par le seed.
- Thème de connexion `reloop` (Backend/infrastructure/keycloak/theme/reloop) : logo et palette originaux.

## Modifier le realm
L'import n'a lieu que si le realm n'existe pas. Après modification du JSON (développement uniquement, les inscrits locaux sont perdus) :
```bash
.venv/Scripts/python scripts/keycloak_reimport.py --yes
```

## Issuer et accès (point critique)
L'`issuer` des jetons = `KEYCLOAK_PUBLIC_URL` + `/realms/reloop` (par défaut `http://localhost:18080/realms/reloop`).
- **Navigateur / services sur l'hôte** : `localhost:18080`.
- **Conteneurs** : valident l'issuer public mais récupèrent les clés par `http://keycloak:8080/...` (`CATALOG_ISSUER` / `CATALOG_JWKS_URL`).
  La validation d'issuer n'est jamais désactivée.
- **Émulateur Android** : `localhost` désigne l'émulateur ; utiliser `10.0.2.2` ⇒ il faut alors un `KEYCLOAK_PUBLIC_URL` unique cohérent (voir ci-dessous).
- **Téléphone** : mettre l'IP LAN du PC dans `KEYCLOAK_PUBLIC_URL` (ex. `http://192.168.1.20:18080`), recréer Keycloak et les services, **mais** :
  Keycloak pose ses cookies de session avec l'attribut `Secure`. Un navigateur les accepte sur `localhost` (contexte sécurisé) et les **refuse en HTTP sur une
  IP LAN** : la connexion depuis un téléphone échouera tant que Keycloak n'est pas servi en HTTPS (proxy TLS local ou certificat de développement).
  **Parcours téléphone/émulateur non exécuté** ; à résoudre avant l'incrément 3.
- Ports : 18080 (8180 est dans une plage réservée par Windows sur ce poste ; vérifier avec `netsh int ipv4 show excludedportrange protocol=tcp`).

## Sessions, jetons, révocation
- Access token 15 min, validé localement (JWKS) : un changement de rôle ou la fermeture d'une session n'est vu par les services qu'à l'expiration
  de l'access token. Le refresh est refusé immédiatement après déconnexion (testé). Révocation immédiate des access tokens : **non implémentée** (introspection
  ou liste de révocation si un besoin est démontré).
- Web : access token en mémoire, pas de `localStorage`. Mobile : refresh token en stockage sécurisé. (À implémenter à l'incrément 3.)

## Production (cible, non réalisée)
HTTPS et hostname fixe, `start` (optimisé) au lieu de `start-dev`, secrets hors dépôt, base dédiée sauvegardée, désactivation du compte bootstrap
après création d'un administrateur nominatif, export du realm sans secrets, `fullScopeAllowed` désactivé avec scopes de rôles explicites
(Keycloak signale cette option comme dépréciée).

## Vérifier
```bash
.venv/Scripts/python -m pytest tests/integration/auth -q    # 76 tests, vrai Keycloak (≈ 3 min)
```
