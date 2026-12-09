# ADR-013 — Migration de la gateway : Spring Cloud Gateway → NGINX Open Source + validateur JWT interne

- **Statut** : accepté et implémenté le 2026-11-20. Remplace la partie « produit de gateway » de [ADR-005](ADR-005-gateway-and-toolchain.md) (les choix de chaîne d'outils d'ADR-005 restent valables). Complète [ADR-012](ADR-012-structure-des-services.md).
- **Contexte** : le schéma pédagogique (`Market.pptx`, plateforme) place une **API Gateway** devant les services (routage, contrôle d'authentification, limitation d'appels). ADR-005 avait retenu Spring Cloud Gateway Server WebMVC 5.0.2 (Java 21), qui fonctionnait. Le sujet de migration impose **une seule API Gateway NGINX** desservant les services Spring Boot et FastAPI, sans dépendance implicite à une offre commerciale.

## Décision
1. **NGINX Open Source 1.28.3** (image `nginx:1.28.3-alpine-otel`, version épinglée) devient l'unique entrée publique des API (`127.0.0.1:18081`, inchangé). Configuration : `Backend/gateway/`.
2. **Validation du JWT par `auth_request`** vers un composant interne **`gateway-auth-service`** (`Backend/services/gateway-auth-service`, FastAPI + PyJWT). Le module `ngx_http_auth_jwt_module` est réservé à NGINX Plus : il n'est ni utilisé ni nécessaire (test de contrat : aucune directive `auth_jwt`).
3. **Séparation des responsabilités** : Keycloak émet les jetons ; le validateur établit l'authenticité d'un jeton ; les services métier décident des droits sur l'action et l'objet (inchangé, et chaque service revalide toujours le jeton).
4. **Limitation d'appels** : `limit_req` par **identité vérifiée** (`sub`, 20 r/s, rafale 60 : mêmes valeurs qu'avant), appliquée après une redirection interne (`try_files` → `@routed`), car `limit_req` précède `auth_request` dans les phases NGINX ; filet par adresse TCP ; `limit_conn` en amont.
5. **Échec fermé** : validateur indisponible ⇒ `503 AUTH_UNAVAILABLE`, jamais un accès.
6. **Résolution dynamique des services** (`resolver 127.0.0.11` + variables dans `proxy_pass`) plutôt que des blocs `upstream` figés au démarrage.
7. **Retour arrière** : il a été testé le 2026-11-20. Le 2026-12-09, le module Spring `api-gateway`, son service Compose `api-gateway-spring` et le runbook ont été **retirés** du dépôt (doublon avec le dossier `Backend/gateway/`, mise en conformité avec l'arborescence du cours). Le code reste récupérable dans l'historique Git (commit 081ca93 et antérieurs).
8. **Observabilité** : `nginx-prometheus-exporter` (compteurs), `gwauth_*` (validateur), spans `ngx_otel_module` → `spanmetrics` (durée et statut par route), journal d'accès JSON.

## Choix du langage du validateur (justification)
| Option | Pour | Contre | Retenu |
|---|---|---|---|
| Module Spring Boot réutilisant `reloop-common` | même code que les services Java | une JVM de plus sur le chemin critique de chaque appel (image 388 Mo, démarrage plus long) ; les services Python n'en tirent aucun bénéfice | non |
| **FastAPI + PyJWT** | mêmes bibliothèques et même contrat que `catalog-service` (`TokenValidator`) ; image 156 Mo ; validation mesurée à 0,84 ms | second langage dans la gateway (déjà présent dans la plateforme) | **oui** |
| `njs` (JavaScript dans NGINX) | pas de composant externe | vérification de signature RS256 et rechargement JWKS à écrire à la main ; moins testable | non |
| OpenResty/Lua | validation dans NGINX | image hors périmètre « NGINX Open Source officiel » ; maintenance | non |

## Conséquences
- **Contrats publics inchangés** (chemins, méthodes, corps d'erreur Problem, `Retry-After`, CORS) : les deux applications et les clients interservices ne changent pas ; `test_gateway.py` (18 tests écrits pour Spring) passe **tel quel** sur NGINX.
- **Gains mesurés** : surcoût de la gateway ≈ +3,7 ms (p50) contre ≈ +17 ms ; image 105 Mo contre 388 Mo ; exécution sans privilège.
- **Pertes / dettes assumées** : un composant de plus (validateur) dont l'indisponibilité coupe l'API (par conception) ; pas de pool de connexions vers l'amont ; durée par route disponible seulement avec les traces (`OTEL_ENABLED=true`) ; routes modifiables seulement par reconstruction de l'image ; le validateur n'émet pas de span.
- **Non fait** : haute disponibilité (une instance de chaque), stockage partagé de la limitation, TLS, WebSocket/SSE (inutilisés).
- **Vérification** : [rapport de recette](../evidence/migration-nginx-20261120/RAPPORT.md) ; tests : `tests/contract/test_gateway_config.py` (routes vs contrat OpenAPI, règles de sécurité), `tests/integration/services/test_nginx_gateway.py` et `test_gateway.py` (gateway réelle), `Backend/services/gateway-auth-service/tests/unit` (23 tests du validateur).
