# ADR-012 — Structure des services : paquets `com.reloop.<domaine>` et couches explicites

**Statut** : acceptée — **implémentée et vérifiée le 2026-11-20** — **option C remplacée en partie par l'[ADR-040](ADR-040-couches-jpa-et-lombok.md) (2026-12-15) : JPA, interfaces de service, `entity/` et `mapper/` généralisés ; le reste (paquets, couches, Python) reste valable** — **Volet** : 3 (plateforme et API) — **Sources** : supports `Market_decoupage_microservices` (diapositives 4 à 7), dépôt de référence `amlmbr/GestionSurveillance` (arborescence observée : `controllers`, `dto`, `entity`, `repo`, `sec`, `services`)

## Contexte
Avant la refonte, chaque service Java était plat (`fr.efrei.reloop.orders` : un `Dto.java` de 12 enregistrements imbriqués, un `OrderService` mêlant règles métier et SQL, des classes `Routes`) et chaque service Python regroupait tout dans `main.py` (467 lignes de cas d'usage et de SQL dans `service.py`). Un lecteur (ou le jury) ne retrouvait pas facilement « où est le code qui s'exécute ». Le sujet demande des responsabilités visibles : controller, service, repository, dto.

## Options
| Option | Pour | Contre |
|---|---|---|
| A. Laisser à plat | aucun risque | illisible, écart avec les supports |
| B. Copier le dépôt de référence (JPA + `entity` + mapper partout) | ressemble au modèle | impose JPA et des entités doublons de la base ; l'ADR-004 et AGENTS.md imposent déjà du SQL explicite et des migrations Flyway |
| C. **Paquets du dépôt de référence, persistance SQL explicite conservée** | lisible, aucun changement de comportement, cohérent avec les migrations | `entity` et `mapper` rares |

## Décision
Option **C**.
- **Java** : paquet racine `com.reloop.<domaine>` (groupId Maven `com.reloop`), classe `…Application` à la racine, sous-paquets `controllers`, `dto`, `services`, `repo`, `sec`, `config`, `exceptions`, et `clients`, `entity`, `mapper`, `events` **seulement s'ils sont utilisés**. Objets d'API nommés `…Request` / `…Response`, un fichier par objet. Le SQL est dans `repo/` (`JdbcClient`), les transactions restent dans `Backend/services/`. Le module partagé `reloop-common` suit la même convention (`com.reloop.common`).
- **Python** : `routers`, `schemas`, `services`, `clients`, `repositories`, `security`, `core`, `exceptions` (+ `graphql/` pour le catalogue) ; `main.py` ne fait que câbler. `models/` n'est pas créé (pas d'ORM).
- **Maven** : un seul wrapper (`Backend/services/mvnw`) et un POM parent ; un module par service, construit par `-pl <module> -am`. Pas de `mvnw` par service : l'image Docker n'en a pas besoin et un seul wrapper évite de dupliquer la version de Maven.
- **Innovations** : pas de service supplémentaire par innovation. `Backend/services/` héberge aussi les deux services Python qui les portent (`repairs-service`, `assistant-service` ; avant le 2026-12-09 ils étaient dans un dossier `innovations/` séparé) ; les fiches A1–A10 sont dans `docs/innovations/`.

## Conséquences
- (+) Un contrôleur ne contient aucune requête SQL ; un `repo` ne contient aucune règle ; les tests d'intégration existants (234 + 76 + …) passent sans changement de comportement.
- (+) Le contrôle de dérive du schéma GraphQL (`tests/unit/test_validation_and_contract.py`) reste le garde-fou de l'API du catalogue après la scission de `schema.py` en 8 fichiers.
- Écarts assumés avec le dépôt de référence (relevé le 2026-11-20) : pas de paire interface + `…Impl` pour les services (une seule implémentation, classes concrètes injectées par constructeur) ; `sec` du dépôt de référence contient aussi des entités et dépôts d'utilisateurs, ici l'identité vient de Keycloak ; pas de `ai/` (l'assistant est un service Python distinct).
- (−) Plus de fichiers (97 fichiers Java sous `src/main`, contre 37 avant). Les DTO ne sont plus consultables dans un fichier unique.
- (−) `entity` et `mapper` sont peu présents ; ce choix est assumé et expliqué dans [structure-des-dossiers.md](../architecture/structure-des-dossiers.md).
- Plan B : si une base JPA devenait nécessaire, introduire `entity/` et `mapper/` service par service sans toucher aux contrats.
- Risque résiduel : aucun test JUnit unitaire n'existait avant la refonte ; quelques tests purs ont été ajoutés (voir `RAPPORT.md`).
