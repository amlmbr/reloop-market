# reloop-common : bibliothèque Java partagée

**Rôle** : code commun des trois services Java (`orders-service`, `payment-service`, `stock-service`). Ce n'est **pas** un service : aucun port, aucun conteneur ; elle est compilée avec eux par Maven.

| Paquet | Contenu |
|---|---|
| `com.reloop.common.exception` | erreurs normalisées au format RFC 9457 (`application/problem+json`) : `ApiException`, `GlobalExceptionHandler`, `Problems` |
| `com.reloop.common.config` | `CorrelationFilter` : identifiant de corrélation propagé dans les journaux et les événements |
| `com.reloop.common.security` | validation des jetons JWT Keycloak, règles de route (`RouteRule`, `PublicRoute`), réponses 401/403 normalisées |
| `com.reloop.common.service` | `IdempotencyService` : une clé `Idempotency-Key` rejoue la même réponse sans refaire l'écriture |
| `com.reloop.common.event` | `OutboxWriter` : écrit l'événement dans la table `outbox_events` **dans la transaction** de l'écriture métier |
| `com.reloop.common.dto` | `Link`, `Linked` : liens hypermédia (ADR-023) |

## Vue d'ensemble
Bibliothèque **Java** partagée par `orders-service`, `stock-service` et `payment-service` : sécurité JWT (rôles, identité de l'appelant), **idempotence** (table des clés, rejeu), **outbox transactionnelle**, format d'erreur unique (Problem JSON, identifiant de corrélation), journaux JSON. **Pourquoi** : écrire une fois les mécanismes transverses les plus délicats plutôt que trois fois différemment.

## Pourquoi
Un seul endroit pour les règles transverses (erreurs, sécurité, idempotence, outbox) : chaque service les applique de la même façon, et un défaut corrigé ici l'est partout.

## Tester
```bash
python scripts/maven_test.py reloop-common      # tests de la bibliothèque seule (dans Docker, JDK 21)
```

Voir ADR-006 (idempotence, outbox), ADR-012 (structure des services).

## Structure du code (JPA, ADR-040)
`entity/` (`OutboxEvent`, `IdempotencyKey` : tables présentes dans le schéma de chaque service), `repository/` (`OutboxEventRepository`, `IdempotencyKeyRepository` ; l'insertion de clé d'idempotence reste `INSERT … ON CONFLICT DO NOTHING`, arbitre atomique), `event/OutboxWriter`, `service/IdempotencyService`. Chaque service déclare le scan (`@EntityScan("com.reloop")`, `@EnableJpaRepositories("com.reloop")`). Tests d'intégration sur base jetable : `src/test/java/com/reloop/common/persistence`.
