# ADR-025 — auth-service : une façade devant Keycloak

Date : 2026-12-07 · Statut : accepté et appliqué (demandé par l'utilisateur ; remplace sur ce point ADR-022)

## Contexte
Le cours attend un `auth-service`. Keycloak tient déjà l'identité ([ADR-003](ADR-keycloak-identity.md)). L'utilisateur avait d'abord choisi de
garder Keycloak seul, puis a demandé de créer `auth-service` avec le guide de configuration.

## Décision
- `Backend/services/auth-service` (FastAPI, port 8008) expose `/v1/auth/config|authorize|token|refresh|logout|me|roles` et **délègue tout** à
  Keycloak : Authorization Code + PKCE S256.
- Il ne reçoit **aucun mot de passe**, ne détient aucun secret de client, ne signe aucun jeton, n'a pas de base de données.
- `config`, `authorize`, `token`, `refresh`, `logout` sont les seules routes publiques de la passerelle (chemins exacts, limite basse par adresse). *Amendement (ADR-038) : s'y ajoute la lecture `GET`/`HEAD /v1/catalog/images/{id}.jpg` des photographies de produits.*
  `me` et `roles` exigent un jeton, revalidé par le service.
- Les applications web et mobile continuent de parler directement à Keycloak : elles ne sont pas modifiées.

## Conséquences et limites
- Keycloak reste la seule source d'identité et de rôles ; les droits sont toujours décidés par chaque service.
- La façade n'est utile qu'aux clients qui veulent passer par la passerelle (scripts, intégrateurs, démonstration).
- La déconnexion ferme la session et le refresh token ; un access token déjà émis reste valable jusqu'à son expiration (15 min au plus).

Guide (accès à la console, comptes, rôles, jetons) : [README du service](../../Backend/services/auth-service/README.md).
Preuves : `Backend/services/auth-service/tests/unit`, `tests/integration/services/test_auth_service.py` (vrai Keycloak), `tests/contract`.
