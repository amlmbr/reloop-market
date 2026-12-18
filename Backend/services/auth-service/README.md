# auth-service — connexion, jetons et rôles (façade devant Keycloak)

Port 8008 ; publié par la passerelle sous `http://localhost:18081/v1/auth/`. FastAPI, mêmes couches que les autres services
(`routers/`, `services/`, `clients/`, `schemas/`, `security/`, `core/`).

**Ce qu'il fait** : expose la configuration de connexion, redirige vers Keycloak, échange le code contre les jetons, les renouvelle, ferme la
session, renvoie l'identité et les rôles d'un jeton.
**Ce qu'il ne fait pas** : il ne reçoit aucun mot de passe, ne signe aucun jeton, ne stocke rien et n'accorde aucun droit. Keycloak garde les
comptes ; chaque service métier revalide le jeton et décide. Les applications web et mobile parlent toujours directement à Keycloak.

## Vue d'ensemble
| | |
|---|---|
| **Technologie** | Python 3.12 · FastAPI |
| **Port** | 8008 (publié par la passerelle sous `/v1/auth/`) |
| **Protocoles** | REST vers Keycloak (OIDC) |

### Pourquoi une façade
Les applications ne parlent pas directement à Keycloak : `auth-service` expose **cinq routes** (`config`, `authorize`, `token`, `refresh`, `logout`) pour le flux **Authorization Code + PKCE**. **Aucun service de ReLoop ne reçoit ni ne stocke de mot de passe** : la saisie se fait sur la page Keycloak. Le service reste sans état et ne connaît pas les droits métier.

## 1. Routes

| Méthode et chemin | Jeton | Rôle de la route |
|---|---|---|
| `GET /v1/auth/config` | non | émetteur, clients autorisés, méthode PKCE |
| `GET /v1/auth/authorize` | non | redirige (302) vers la page de connexion Keycloak |
| `POST /v1/auth/token` | non | code + `code_verifier` → jetons |
| `POST /v1/auth/refresh` | non | refresh token → nouveaux jetons |
| `POST /v1/auth/logout` | non | ferme la session (rejouable, 204) |
| `GET /v1/auth/me` | oui | `sub`, rôles, client, expiration |
| `GET /v1/auth/roles` | oui | liste des rôles, avec ceux que porte le jeton |

Les cinq routes sans jeton sont les seules de toute l'API ; la passerelle les limite à 10 appels par seconde et par adresse
(`RELOOP_RATE_LOGIN`).

## 2. Démarrer

Depuis la racine du projet :

```powershell
python scripts/setup.py
```
```powershell
docker compose --profile core up -d --build
```

`setup.py` crée ou complète le `.env` racine avec des mots de passe aléatoires. Keycloak importe le realm au premier démarrage.

## 3. Accéder à Keycloak

| Quoi | Où |
|---|---|
| Console d'administration | http://localhost:18080 |
| Découverte OpenID Connect | http://localhost:18080/realms/reloop/.well-known/openid-configuration |
| Page de compte d'un utilisateur | http://localhost:18080/realms/reloop/account |

### Identifiants : où ils sont

Aucun mot de passe n'est écrit dans le dépôt. Ils sont dans le fichier `.env` à la racine (jamais versionné). Pour les lire :

```powershell
notepad .env
```

| Usage | Nom d'utilisateur | Variable du `.env` pour le mot de passe |
|---|---|---|
| Console d'administration Keycloak | `kc_admin` (ou `KEYCLOAK_ADMIN_USER`) | `KEYCLOAK_ADMIN_PASSWORD` |
| Comptes de démonstration (tableau ci-dessous) | `admin.demo`, `customer.a`… | `SEED_USER_PASSWORD` (commun) |
| Base PostgreSQL de Keycloak | `keycloak` | `PG_KEYCLOAK_PASSWORD` |
| Client technique des commandes | `reloop-orders-service` | `KEYCLOAK_ORDERS_CLIENT_SECRET` |
| Client technique des réparations | `reloop-repairs-service` | `KEYCLOAK_REPAIRS_CLIENT_SECRET` |

Ne copiez jamais ces valeurs dans un fichier versionné, un message ou une capture.

## 4. Rôles et comptes

| Rôle | Droits | Compte de démonstration |
|---|---|---|
| `admin` | administration complète | `admin.demo` |
| `catalog_manager` | catalogue | `catalog.demo` |
| `analyst` | indicateurs et rapports (lecture) | `analyst.demo` |
| `logistics` | stock, exemplaires, qualité, expédition | `logistics.demo` |
| `sales` | clients commerciaux et commandes | `sales.demo` |
| `customer` | ses propres commandes et réparations (rôle par défaut à l'inscription) | `customer.a`, `customer.b` |
| `service_account` | appels entre services | clients `reloop-*-service` |

Le détail route par route est dans le contrat : champ `x-roles` de `Backend/contracts/openapi/reloop-api.v1.yaml`.

## 5. Comment le realm est configuré

Tout est dans `Backend/infrastructure/keycloak/realm/reloop-realm.json`, importé au premier démarrage.

| Réglage | Valeur |
|---|---|
| Realm | `reloop` |
| Inscription libre | oui (le nouveau compte n'a que `customer`) |
| Politique de mot de passe | 10 caractères au moins |
| Protection contre la force brute | activée |
| Access token | 15 min (5 min pour les clients techniques) |
| Session inactive / maximale | 30 min / 10 h |
| Refresh token | à usage unique (rotation, aucune réutilisation) |
| Thème de connexion | `reloop` |

### Clients

| Client | Type | Adresse de retour |
|---|---|---|
| `reloop-customer-web` | public, PKCE S256 | `http://localhost:8081/auth/callback` |
| `reloop-admin-web` | public, PKCE S256 | `http://localhost:8082/auth/callback` |
| `reloop-customer-mobile` | public, PKCE S256 | `reloopcustomer://auth/callback` |
| `reloop-orders-service` | confidentiel, Client Credentials | — |
| `reloop-repairs-service` | confidentiel, Client Credentials | — |

La connexion par mot de passe direct (« password grant ») et le flux implicite sont désactivés sur tous les clients.

Chaque client porte deux « mappers » qui façonnent le jeton :
- `reloop-api-audience` : ajoute `reloop-api` dans `aud` (les services refusent un jeton sans cette audience) ;
- `reloop-roles` : met les rôles du realm dans le claim `roles` (liste simple).

### Refaire la configuration à la main (pour comprendre ou pour la soutenance)

Dans la console, après connexion avec le compte d'administration :
1. **Create realm** → nom `reloop`.
2. **Realm roles** → créer les sept rôles du tableau de la partie 4.
3. **Clients → Create client** → `reloop-admin-web`, *Client authentication* désactivé, seul *Standard flow* coché ;
   *Valid redirect URIs* `http://localhost:8082/auth/callback` ; *Web origins* `http://localhost:8082`.
4. Onglet **Advanced** du client → *Proof Key for Code Exchange* = `S256`.
5. Onglet **Client scopes** → scope dédié du client → **Add mapper** : un mapper *Audience* (`reloop-api`, dans l'access token) et un mapper
   *User Realm Role* (claim `roles`, multivalué, dans l'access token).
6. **Users → Add user** → onglet *Credentials* pour le mot de passe, onglet *Role mapping* pour le rôle.

Une modification faite dans la console reste locale. Pour la versionner, la reporter dans le fichier JSON (avec des variables `${...}` à la
place des secrets), puis réimporter (efface les comptes inscrits localement) :

```powershell
.venv\Scripts\python.exe scripts\keycloak_reimport.py --yes
```

Comparer la configuration active au fichier versionné :

```powershell
.venv\Scripts\python.exe scripts\keycloak_compare.py
```

## 6. Les jetons

| Jeton | Sert à | Durée | Où il va |
|---|---|---|---|
| Access token | appeler les API (`Authorization: Bearer …`) | 15 min | en mémoire côté application |
| Refresh token | obtenir un nouvel access token | 30 min d'inactivité | jamais envoyé aux API métier |
| ID token | afficher le nom de l'utilisateur dans l'application | 15 min | jamais accepté par une API |

Contenu utile de l'access token : `iss` (émetteur), `aud` (`reloop-api`), `sub` (identifiant stable), `azp` (client), `roles`, `typ`
(`Bearer`), `exp`. Il ne contient ni e-mail ni nom.

Chaque service vérifie la signature (clés publiques JWKS), l'algorithme RS256, l'émetteur, l'audience, l'expiration et le type.
Un changement de rôle n'est pris en compte qu'au jeton suivant (au plus 15 min).

### Voir un jeton et se connecter en ligne de commande

```powershell
.venv\Scripts\python.exe scripts\auth_demo.py --user logistics.demo
```

Le script joue la connexion complète, affiche les revendications, appelle `/v1/auth/me` puis se déconnecte. Pour obtenir un access token à
coller dans Postman (valable 15 min, à ne pas partager) :

```powershell
.venv\Scripts\python.exe scripts\auth_demo.py --user admin.demo --show-token
```

### Le parcours, étape par étape

1. L'application génère un `code_verifier` aléatoire et son empreinte `code_challenge` (SHA-256, base64 URL).
2. Elle ouvre `GET /v1/auth/authorize?client_id=…&redirect_uri=…&state=…&code_challenge=…`.
3. L'utilisateur saisit son mot de passe **sur la page Keycloak**.
4. Keycloak renvoie vers `redirect_uri?code=…&state=…` ; l'application vérifie `state`.
5. `POST /v1/auth/token` avec `client_id`, `code`, `code_verifier`, `redirect_uri`.
6. Appels API avec l'access token ; `POST /v1/auth/refresh` avant son expiration ; `POST /v1/auth/logout` pour finir.

## 7. Erreurs fréquentes

| Réponse | Cause | Que faire |
|---|---|---|
| 400 `INVALID_GRANT` | code ou refresh token déjà utilisé, expiré, ou session fermée | se reconnecter |
| 400 `REDIRECT_URI_MISMATCH` | adresse de retour différente de celle du client | reprendre `/v1/auth/config` |
| 401 | jeton absent, expiré, ID token utilisé à la place, mauvais émetteur | renouveler le jeton |
| 403 sur une API métier | le rôle ne suffit pas | voir `x-roles` dans le contrat |
| 429 | trop de tentatives depuis la même adresse | attendre une seconde |
| 503 `IDENTITY_UNAVAILABLE` | Keycloak arrêté | `docker compose --profile core up -d keycloak` |

## 8. Tester

```powershell
.venv\Scripts\python.exe -m pytest Backend/services\auth-service\tests -q
```
```powershell
.venv\Scripts\python.exe -m pytest tests\integration\services\test_auth_service.py -q
```

## Particularités de fonctionnement

Keycloak tourne en mode développement (HTTP) : ce n'est pas une configuration de production. La révocation immédiate d'un access token déjà
émis n'est pas implémentée. Voir aussi `docs/runbooks/keycloak.md`.
