# Image de stock-service ; Java 21 (Temurin) pour la compilation et l'exécution. Contexte : Backend/services (POM parent et reloop-common).
#   docker build -f Backend/services/stock-service/Dockerfile --build-context contracts=Backend/contracts Backend/services
FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /w
# Derrière un intermédiaire TLS (antivirus, proxy d'entreprise) : déposer le PEM de l'autorité racine dans Backend/services sous le nom
# `corporate-ca.pem` (jamais versionné : voir .gitignore). Sans ce fichier, les autorités par défaut de l'image sont utilisées.
# pom.xml n'est là que pour que le COPY avec joker n'échoue pas quand le PEM est absent.
COPY pom.xml corporate-ca*.pem /tmp/ca/
RUN if [ -f /tmp/ca/corporate-ca.pem ]; then \
      cp /tmp/ca/corporate-ca.pem /usr/local/share/ca-certificates/corporate-ca.crt && update-ca-certificates \
      && keytool -importcert -noprompt -trustcacerts -cacerts -storepass changeit -alias corporate-ca -file /tmp/ca/corporate-ca.pem; \
    fi
COPY mvnw pom.xml ./
COPY .mvn .mvn
# Maven lit le POM de tous les modules ; seules les sources nécessaires à CE service sont copiées.
COPY reloop-common/pom.xml reloop-common/pom.xml
COPY api-gateway/pom.xml api-gateway/pom.xml
COPY orders-service/pom.xml orders-service/pom.xml
COPY stock-service/pom.xml stock-service/pom.xml
COPY payment-service/pom.xml payment-service/pom.xml
COPY reloop-common/src reloop-common/src
COPY stock-service/src stock-service/src
# Contrat gRPC : contexte supplémentaire `contracts` (compose : additional_contexts), même position relative que dans le dépôt.
COPY --from=contracts proto /contracts/proto
RUN --mount=type=cache,target=/root/.m2 chmod +x mvnw && ./mvnw -B -ntp -q -pl stock-service -am -DskipTests package \
 && cp stock-service/target/stock-service-1.0.0.jar /app.jar

FROM eclipse-temurin:21-jre
RUN useradd --system --uid 10001 reloop
# Agent OpenTelemetry (traces) : présent dans l'image, ACTIVÉ seulement si OTEL_ENABLED=true (aucun coût sinon).
RUN mkdir -m 755 /otel
ADD --chmod=644 https://repo1.maven.org/maven2/io/opentelemetry/javaagent/opentelemetry-javaagent/2.33.1/opentelemetry-javaagent-2.33.1.jar /otel/agent.jar
USER 10001
COPY --from=build /app.jar /app/app.jar
ENV JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=60"
ENTRYPOINT ["/bin/sh", "-c", "if [ \"$OTEL_ENABLED\" = \"true\" ]; then export JAVA_TOOL_OPTIONS=\"$JAVA_TOOL_OPTIONS -javaagent:/otel/agent.jar\"; fi; exec java -jar /app/app.jar"]
