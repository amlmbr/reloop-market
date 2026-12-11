# Image du job Flink des alertes de stock (ADR-034) : compilation Maven (Java 21 compile pour la cible Java 17), puis image Flink officielle ÉPINGLÉE (version + condensat).
#   docker compose --profile flink build flink-jobmanager
# Derrière un intermédiaire TLS (antivirus, proxy d'entreprise) : le PEM de l'autorité racine est lu depuis Backend/services/corporate-ca.pem (jamais versionné), contexte
# supplémentaire `services` ; sans ce fichier, les autorités par défaut de l'image sont utilisées. pom.xml n'est là que pour que le COPY avec joker n'échoue pas.
FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /w
COPY --from=services pom.xml corporate-ca*.pem /tmp/ca/
RUN if [ -f /tmp/ca/corporate-ca.pem ]; then \
      cp /tmp/ca/corporate-ca.pem /usr/local/share/ca-certificates/corporate-ca.crt && update-ca-certificates \
      && keytool -importcert -noprompt -trustcacerts -cacerts -storepass changeit -alias corporate-ca -file /tmp/ca/corporate-ca.pem; \
    fi
COPY pom.xml ./
RUN --mount=type=cache,target=/root/.m2 mvn -B -ntp -q dependency:go-offline -DskipTests || true
COPY src src
RUN --mount=type=cache,target=/root/.m2 mvn -B -ntp -q -DskipTests package

FROM flink:1.20.2-java17@sha256:f0f0a1bcdad2b1b21246256b4c3754c527833930750a5189270aa639043a25c0
# Mesures du job (Prometheus) : le plugin est livré dans l'image, il suffit de l'activer (FLINK_PROPERTIES du service).
# Point de contrôle : volume monté sur /opt/flink/state, qui doit appartenir à l'utilisateur flink (uid 9999).
RUN mkdir -p /opt/flink/state && chown flink:flink /opt/flink/state
COPY --from=build --chown=flink:flink /w/target/flink-alerts.jar /opt/flink/usrlib/flink-alerts.jar
COPY --chmod=755 start-job.sh /opt/flink/start-job.sh
