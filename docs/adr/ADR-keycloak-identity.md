# ADR-003 — Keycloak comme fournisseur d'identité (remplace le service Auth maison)

**Statut** : acceptée (décision) — **implémentation : non réalisée à l'incrément 1** — **Exigences** : ADP-AUTH-01, ADP-AUTH-02, DOC-AUTH-*

## Contexte
Les documents présentent un service Auth « bonus » : schéma PostgreSQL `auth` (`users`, `roles`, `user_roles`), mots de passe
bcrypt, JWT de 15 minutes émis par `POST /v1/auth/login`. La sécurité des API, elle, reste exigée (401/403, RBAC, JWT validé
à la gateway puis dans chaque service). Écrire soi-même l'émission de jetons, la rotation de refresh tokens et le stockage de
mots de passe est un risque de sécurité sans valeur pédagogique propre.

## Options
| Option | Pour | Contre |
|---|---|---|
| Service Auth maison (schéma des documents) | conforme aux captures | cryptographie et sessions « faites maison » ; second référentiel d'identité |
| **Keycloak (OIDC)** | login, sessions, rôles, refresh, logout, PKCE, JWKS éprouvés ; thème personnalisable | composant lourd en plus ; configuration à maîtriser |

## Décision
- **Keycloak** (realm `reloop`) émet les jetons ; nos services sont des **Resource Servers** qui valident signature, algorithme,
  `iss`, `aud`, `exp`, `nbf` via JWKS. Les **autorisations métier** (rôle, propriété d'un objet) restent dans nos services.
- Clients publics Authorization Code + **PKCE S256** : `reloop-customer-mobile`, `reloop-customer-web`, `reloop-admin-web`.
  Client confidentiel pour les appels de service (`reloop-orders-service`, Client Credentials, audience et rôles limités).
- Keycloak a **sa propre base PostgreSQL `keycloak`**, son propre rôle, ses tables créées/migrées par Keycloak (jamais par Flyway,
  jamais lues par nos services).
- **Le schéma `auth` des captures n'est pas créé** : ni `users.password_hash`, ni `refresh_tokens`, ni émetteur JWT maison.
  Un éventuel schéma de profil/audit applicatif ne contiendrait ni mot de passe ni copie autoritaire des rôles.
- Association client commercial ↔ compte : `orders.customers.(auth_issuer, auth_subject)` (claim `sub`, jamais l'email),
  contrôlée côté serveur, sans FK.
- Le rôle `admin` ReLoop **n'implique pas** l'administration du realm Keycloak.

## Conséquences
- Écart assumé avec les documents (ADP-AUTH-01) : le schéma `auth` et la table `refresh_tokens` disparaissent ; les rôles
  `admin`, `catalog_manager`, `analyst`, `logistics`, `service_account` sont conservés et complétés par `sales` et `customer`.
- Un changement de rôle n'est vu qu'à l'expiration de l'access token (court, ~15 min) ; une révocation immédiate exigerait
  l'introspection ou une liste de révocation (non retenue en V1, à documenter dans `docs/architecture/authentication.md`).
- Le `issuer` doit rester identique pour le navigateur, les conteneurs, l'émulateur et le téléphone : jamais de désactivation
  de la validation d'issuer pour contourner un problème de hostname.
- La configuration locale n'est pas une configuration de production (HTTPS, hostname fixe, secrets externes à documenter).

## État
Implémenté et vérifié (incrément 2) : base `keycloak`, realm importable, clients, rôles, thème, validation JWT et droits dans catalog-service (vrai Keycloak, 76 tests).
Non implémenté : validation dans la gateway et les services Java, applications Expo (connexion), HTTPS local pour téléphone/émulateur.
