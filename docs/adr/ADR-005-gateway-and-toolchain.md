# ADR-005 — Gateway Spring Cloud Gateway et chaîne d'outils

**Statut** : **remplacée pour le produit de gateway par [ADR-013](ADR-013-migration-gateway-nginx.md) (2026-11-20, NGINX)** ; acceptée et implémentée à l'incrément 2 (historique) — **Exigence** : DOC-V3-04

## Écart signalé
- Le fichier `sujet/readme.md` de l'espace de travail note « Gateway → nginx » ; le schéma des documents montre « nginx :8080 » ;
  le texte du projet cite « Kong, Traefik ou NGINX ». La commande du projet impose **Spring Cloud Gateway**. On retient Spring Cloud Gateway.

## Pourquoi
La gateway doit valider des JWT Keycloak (JWKS, `iss`, `aud`), limiter les appels (Redis possible) et s'intégrer à Micrometer/OpenTelemetry :
Spring Cloud Gateway + Spring Security OAuth2 Resource Server le font avec la même pile que les services Java. NGINX est écarté faute de
validation JWT native dans sa version libre.

## Chaîne d'outils (état au 2026-11-03)
- **Java 21 requis ; la machine locale n'a que JDK 17.0.12** → les builds Java passent par une image Maven/Temurin 21 (Docker) : **retenu et exécuté** (voir `docs/runbooks/services.md`).
- Spring Boot 4.1.2, Spring Cloud 2025.1.2 et Keycloak 26.8.1 sont épinglés (pages officielles) ; Expo / Spark / Delta restent à vérifier à leur incrément (`docs/architecture/versions.md`).
- **Gateway implémentée et vérifiée** (`docs/architecture/gateway.md`) ; chaque service revalide le jeton. Limitation d'appels en mémoire (pas de Redis : une seule instance).
