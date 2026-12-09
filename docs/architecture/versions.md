# Versions et compatibilités

Règle : une version n'est « épinglée » que si elle a été **réellement tirée/installée et exécutée** ou lue sur sa page officielle.
Une recherche web non concluante n'est pas une vérification.

## Épinglées et exécutées (incrément 1)

| Composant | Version | Où | Vérification |
|---|---|---|---|
| PostgreSQL | `postgres:16.6` | docker-compose.yml | image tirée, migrations et 107 tests exécutés |
| MongoDB | `mongo:7.0.16` | docker-compose.yml | idem (authentification activée) |
| Flyway | `flyway/flyway:11.3.4` | docker-compose.yml | migrations appliquées depuis une base vide, relance « up to date » |
| Docker Compose | v2.37.1 (Docker Desktop) | poste | `docker compose config` / `up` |
| Keycloak | `quay.io/keycloak/keycloak:26.8.1` | docker-compose.yml | version lue sur keycloak.org/downloads ; image tirée ; realm importé ; 76 tests |
| Python (outillage de tests) | 3.12.0 | poste | venv `.venv` |
| catalog-service | fastapi 0.162.0, strawberry-graphql 0.339.1, PyJWT 2.15.1, cryptography 50.0.2, pydantic 2.14.2, starlette 1.10.0, uvicorn 0.54.0, pymongo 4.13.2 | `Backend/services/catalog-service/requirements.txt` ; image `python:3.12-slim` | image construite et exécutée ; tests unitaires + intégration |
| Java | Temurin 21.0.13 (`eclipse-temurin:21-jre`), compilation `maven:3.9-eclipse-temurin-21`, Maven 3.9.9 (wrapper) | Backend/services/Dockerfile | jars construits et exécutés |
| Spring Boot | 4.1.2 (spring.io/projects/spring-boot, 2026-11-03) | Backend/services/pom.xml | 3 services démarrés, 97 tests |
| Spring Cloud | 2025.1.2 « Oakwood » (spring.io/projects/spring-cloud : 4.1.x pris en charge à partir de 2025.1.2) | Backend/services/pom.xml (BOM) | utilisé par la gateway |
| NGINX (gateway publique) | image `nginx:1.28.3-alpine-otel` (1.28.3, ngx_otel_module) | gateway | `nginx -V`, `nginx -t`, 18 + 21 + 5 tests d'intégration |
| nginx-prometheus-exporter | `nginx/nginx-prometheus-exporter:1.5.1` | docker-compose.yml | cible Prometheus « up » |
| gateway-auth-service | Python 3.12, FastAPI 0.162.0, PyJWT 2.15.1 | Backend/services/gateway-auth-service | 23 tests unitaires + intégration |
| Spring Cloud Gateway (historique, retour arrière) | `spring-cloud-starter-gateway-server-webmvc` 5.0.2 (BOM Spring Cloud 2025.1.2) | Backend/services/api-gateway | retour arrière exécuté le 2026-11-20 |
| Resilience4j | 2.3.0 (circuitbreaker, retry, bulkhead) | orders-service | circuit observé OPEN puis CLOSED |
| Expo SDK | 58.0.22 (docs.expo.dev : React Native 0.88, React 19.3.0, Node ≥ 22.13) ; expo-router ~58.0.29, react-native-reanimated 4.7.1, react-native-worklets 0.13.0, react-native-web ^0.21.4, expo-auth-session ~58.0.16 | package.json des apps (fixées par `expo install`) | bundle web exporté, 26 scénarios e2e |
| TypeScript / TanStack Query | TypeScript ~6.0.3 (imposé par Expo) ; @tanstack/react-query ^5.105.3 | package.json | `tsc --noEmit` propre |
| Playwright | @playwright/test 1.64.1, Chromium 1248 | tests/e2e | 26 scénarios |
| Outils de contrat | openapi-spec-validator 0.9.0, PyYAML 6.0.3, jsonschema 4.25.0 | Backend/data/database/requirements.txt | contrats validés |
| psycopg / pymongo / pytest / python-dotenv | 3.2.9 / 4.13.2 / 8.4.1 / 1.1.1 | Backend/data/database/requirements.txt | installés, tests exécutés |

Remarque réseau : `pip` échouait (`CERTIFICATE_VERIFY_FAILED`, certificat d'un intermédiaire TLS dans le magasin Windows).
Résolu **sans désactiver TLS** en exportant le magasin de certificats Windows en PEM et en passant `pip install --cert <pem>`.

## Épinglées et exécutées (incrément 4, lues le 2026-11-03)

| Composant | Version | Source / vérification |
|---|---|---|
| Apache Kafka | `apache/kafka:4.3.2` (KRaft) | tag Docker Hub le plus récent non candidat ; courtier démarré, 3 topics, arrêt/reprise testés |
| Apache Spark | 4.0.5 (`apache/spark:4.0.5-scala2.13-java21-python3-ubuntu`) | tag Docker Hub ; spark.apache.org liste 4.0.5 (2026-10-27) ; pipeline exécuté |
| Delta Lake | 4.0.1 (`delta-spark_2.13`) | docs.delta.io/releases : Delta 4.0.x ↔ Spark 4.0.x ; Maven Central confirme l'artefact |
| Connecteur Kafka Spark | `spark-sql-kafka-0-10_2.13:4.0.5` | Maven Central, même numéro que Spark |
| hadoop-aws (S3A) | 3.4.1 | version Hadoop embarquée par Spark 4.0 |
| MinIO / mc | `RELEASE.2025-10-15T17-29-55Z` / `RELEASE.2025-08-13T08-35-41Z`, **compilés** (Go 1.26) | **aucune image officielle disponible** (Docker Hub, Quay) : ADR-008 |
| Prometheus / Grafana | v3.15.1 / 13.2.5 | tags Docker Hub ; tableaux de bord, règles et alertes provisionnés et testés |
| OpenTelemetry | agent Java 2.33.1 (Maven Central) ; collecteur contrib 0.164.0 ; Tempo 2.10.10 | trace gateway → orders → inventory → payment observée dans Tempo |
| kafka-exporter | danielqsj/kafka-exporter v1.11.0 | débit des topics |
| confluent-kafka / deltalake / pyarrow / psycopg-pool / prometheus-client (Python) | 2.16.1 / 1.6.6 / 26.0.1 / 3.2.6 / 0.26.0 | installés dans `.venv` (via `--cert`), tests exécutés |
| Micrometer Prometheus | version gérée par Spring Boot 4.1.2 | `/actuator/prometheus` collecté |

## À vérifier à leur incrément (non épinglées)

| Composant | Contrainte | Constat actuel |
|---|---|---|
| (résolu) Spring Boot / Spring Cloud | voir ci-dessus | **Spring Boot 4.1.2 affiché comme courant sur spring.io/projects/spring-boot** ; la recherche web suggère Boot 4.x ↔ Spring Cloud 2025.1.x (« Oakwood ») et un blog officiel indiquant que 2025.0.0 est incompatible avec Boot 4.0.1+ ; **non confirmé sur la page officielle** |
| Expo SDK / React Native / Reanimated | `npx expo install` impose les versions | SDK 55 probable ; à confirmer sur expo.dev |
| (résolu) Spark / Delta / Kafka / MinIO / Prometheus / Grafana / OTel | voir ci-dessus | épinglés le 2026-11-03 |
