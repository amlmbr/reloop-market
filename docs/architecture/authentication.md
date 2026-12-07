# Authentification et autorisation — conception (Keycloak / OIDC)

> **État (incrément 2).** Implémenté et vérifié avec un vrai Keycloak : realm, clients, rôles, thème, flux PKCE, refresh, logout, compte de service ;
> validation JWT + droits dans **catalog-service, orders, inventory et payment** (droits par route dans la chaîne de filtres, contrôle d'objet client A ≠ client B).
> Gateway : jeton validé à l'entrée, puis revalidé par chaque service. **Non implémenté** : connexion des applications Expo,
> BFF web (non retenu : SPA publique + access token en mémoire), HTTPS local pour téléphone/émulateur.
> Exploitation : [runbook Keycloak](../runbooks/keycloak.md). Décision et écarts avec les documents : [ADR-003](../adr/ADR-keycloak-identity.md).

## Convention d'erreurs
- REST : jeton absent/invalide/expiré → **401** (`WWW-Authenticate: Bearer`) ; rôle insuffisant → **403** ; objet d'un autre client → **404**.
- GraphQL : jeton absent/invalide → **HTTP 401** (rejeté avant l'exécution) ; droit manquant ou erreur métier → **HTTP 200** avec `errors[].extensions.code`
  (`FORBIDDEN`, `VALIDATION_ERROR`, `NOT_FOUND`, `CONFLICT`, `NOT_DELETABLE`) et `correlation_id`. Une erreur de résolution n'est donc pas un statut 403.
- Chaque refus 401/403 est journalisé (date, `sub`, action, `correlation_id`), jamais le jeton.

## Responsabilités
| Keycloak | Services ReLoop |
|---|---|
| utilisateurs, mots de passe, sessions, login, refresh, logout, émission des jetons | validation du jeton (signature, algorithme, `iss`, `aud`, `exp`, `nbf`) |
| rôles du realm | autorisation métier par endpoint / opération GraphQL **et** par objet (un client ne lit que ses commandes) |

## Clients Keycloak (realm `reloop`)
| Client | Type | Flux |
|---|---|---|
| `reloop-customer-mobile` (Expo) | public | Authorization Code + PKCE S256 |
| `reloop-customer-web` | public | Authorization Code + PKCE S256 |
| `reloop-admin-web` | public | Authorization Code + PKCE S256 |
| `reloop-orders-service` | confidentiel | Client Credentials (réserver du stock, demander un paiement) |
| `reloop-repairs-service` | confidentiel | Client Credentials (lire catalogue et stock, réserver / libérer / installer un exemplaire) |

Password grant et Implicit Flow désactivés ; redirect URIs explicites, sans joker. L'access token (audience = API) est envoyé en
`Authorization: Bearer` ; l'ID token n'appelle jamais une API.

## Rôles et droits (matrice de référence reprise des documents, étendue)
Lecture `L`, écriture `E`, interdit `—` (403). `sales` et `customer` sont des ajouts ReLoop. **À valider par les tests au moment de l'implémentation.**

| Action | admin | catalog_manager | analyst | logistics | sales | customer | service_account |
|---|---|---|---|---|---|---|---|
| `GET /v1/orders` | L | — | L | L | L | ses commandes | L |
| `POST /v1/orders` | E | — | — | — | E | E (pour lui) | E |
| GraphQL lire le catalogue | L | L | L | L | L | L (publié, actif) | L |
| GraphQL mutation produit | E | E | — | — | — | — | — |
| `GET /v1/warehouses` | L | — | L | L | — | — | — |
| `PUT /v1/inventory/{id}` | E | — | — | E | — | — | E |
| `GET /v1/dashboard/summary` | L | L | L | L | — | — | — |
| administration des utilisateurs | via composant serveur dédié | — | — | — | — | — | — |

## Périmètre des comptes techniques (par appel)
Un compte technique est un client Keycloak confidentiel (Client Credentials) portant **uniquement** le rôle `service_account`, sans connexion à l'écran. Les droits ci-dessous sont ceux **déclarés** dans `sec/RouteRules.java` de chaque service Java et dans les rôles GraphQL du catalogue ; ils sont exercés par les tests d'intégration (`tests/integration/services`, `tests/integration/repairs`).

| Appelant (client Keycloak) | Appel | Service | Droit utilisé |
|---|---|---|---|
| `reloop-orders-service` | lire un produit (GraphQL `product`) | catalog-service | `service_account` ∈ `READERS` (lecture seule ; aucune mutation) |
| | `POST /v1/inventory/reservations`, `…/{id}/confirm`, `…/release`, `…/consume` | stock-service | `admin`, `service_account` (réservation atomique ; jamais d'écriture directe du stock) |
| | `POST /v1/payments`, `GET /v1/payments?order_id=` | payment-service | `admin`, `service_account` (paiement simulé ; aucune donnée de carte) |
| `reloop-repairs-service` | lire les produits (GraphQL `products`) | catalog-service | `service_account` ∈ `READERS` |
| | `GET /v1/inventory/units`, `GET /v1/inventory/units/{id}`, `GET /v1/inventory/movements` | stock-service | `service_account` ∈ lecteurs de stock / mouvements |
| | `POST /v1/inventory/units/{id}/reserve`, `…/release`, `…/install` | stock-service | `admin`, `service_account` (`install` : aussi `logistics`) |
| *(aucun)* assistant-service | tous ses appels (outils) | passerelle | **jeton de l'utilisateur rejoué** : droits et contrôle d'objet de l'utilisateur ; l'assistant n'a **aucun** compte technique |
| *(aucun)* insights-service | lecture du schéma `analytics` | PostgreSQL | rôle SQL `insights_svc` (SELECT seulement) ; aucun appel HTTP sortant |

Ce que le compte technique **ne peut pas** faire : se connecter à une application (flux navigateur désactivé), lire `GET /v1/alerts` ou le tableau de bord (403, rôles internes humains seulement), créer ou modifier un produit (mutation GraphQL réservée à `admin` et `catalog_manager`). Le jeton technique vit 5 minutes ; l'audience `reloop-api` est exigée.

## Sessions et jetons
- Access token court (~15 min). Un changement de rôle ou une révocation de session n'est vu par les services qu'à l'expiration de
  l'access token (validation locale par JWKS). Révocation immédiate : non retenue en V1 ; options (introspection, liste de
  révocation) à documenter si un besoin est démontré.
- Mobile : stockage sécurisé du refresh token (Keychain/Keystore). Web : access token en mémoire, pas de `localStorage`.
- Association client commercial : `orders.customers.(auth_issuer, auth_subject)` depuis `iss`/`sub` du jeton validé.

## Accès à Keycloak (à résoudre explicitement à l'implémentation)
L'issuer doit être identique pour le navigateur, les conteneurs, l'émulateur et le téléphone (hostname fixe, p. ex. nom DNS local ou
IP LAN configurée) ; la validation d'issuer n'est jamais désactivée.
