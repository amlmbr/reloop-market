# gateway-auth-service : validation des jetons pour la passerelle NGINX

**Rôle** : petit service qui répond à la question « ce jeton est-il valide ? » pour la passerelle NGINX (`auth_request`). Il ne connaît ni les utilisateurs ni les droits métier : il vérifie le jeton, et chaque service applique ensuite ses propres droits.

| | |
|---|---|
| Technologie | Python, FastAPI |
| Port | `8009`, **interne seulement** (aucun port publié ; appelé par la passerelle `Backend/gateway`) |
| Données | aucune (cache en mémoire de la clé publique JWKS de Keycloak) |
| Dépend de | Keycloak (JWKS) |

## Vue d'ensemble
| | |
|---|---|
| **Technologie** | Python 3.12 · FastAPI · validation JWT (JWKS) |
| **Port** | 8009 (réseau interne) |
| **Protocoles** | HTTP appelé par NGINX (`auth_request`) |

### Pourquoi un petit service dédié
NGINX Open Source ne valide pas les jetons : il demande à ce service « ce jeton est-il valide ? ». Le service vérifie la **signature (JWKS de Keycloak)**, l'émetteur, l'audience et l'expiration, et publie des **mesures** (décisions, durée de validation, âge du JWKS). La **revalidation reste faite par chaque service** : la passerelle n'est jamais la seule barrière.

## Ce qu'il fait
- `GET /validate` : contrôle la **signature**, l'**émetteur** et l'**expiration** du jeton ; répond **204** (avec les en-têtes `X-Auth-Sub`, `X-Auth-Roles`, `X-Auth-Client` transmis aux services), **401** (jeton refusé, avec la raison) ou **503** (clés de Keycloak indisponibles). La passerelle ne laisse passer aucune route protégée sans cette réponse ; la chaîne de requête n'est jamais journalisée.
- Met en cache le JWKS et le rafraîchit ; expose l'**âge du JWKS** et le nombre de décisions par issue (Prometheus), pour voir un problème de clé avant qu'il ne bloque les utilisateurs.

## Configuration
`GWAUTH_ISSUER`, `GWAUTH_JWKS_URL`.

## Santé et mesures
`GET /health/live`, `GET /health/ready`, `GET /metrics` (`gwauth_decisions_total`, durée de validation, âge du JWKS ; scruté par Prometheus sous le service `gateway-auth-service`).

## Lancer et tester
```bash
docker compose --profile core up -d --build gateway-auth-service api-gateway
cd Backend/services/gateway-auth-service && ../../../.venv/Scripts/python -m pytest tests -q
```

## Voir aussi
`Backend/gateway/README.md`, ADR-013 (migration vers NGINX), ADR-025.
