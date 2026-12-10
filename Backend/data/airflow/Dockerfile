FROM apache/airflow:2.10.5-python3.12
# Image officielle d'Apache Airflow, complétée par : le client Kafka (même version que le relais de l'outbox) et, pour le RAPPORT HEBDOMADAIRE du chiffre d'affaires (ADR-035),
# Java + PySpark + Delta (vrai calcul Spark batch lancé par le DAG) et les bibliothèques d'export (PDF, XLSX) et de relecture.
# Les DAGs et le contrat d'événements sont montés en lecture seule par Compose.
# Derrière un intermédiaire TLS d'entreprise : le PEM des autorités racine se dépose UNE fois dans Backend/services/corporate-ca.pem (jamais versionné : voir .gitignore), comme pour
# les services Java et l'image Flink ; contexte supplémentaire `services`. Sans ce fichier, les autorités par défaut sont utilisées. Le certificat est donné à pip de toutes les façons :
# la construction de PySpark lance un pip fils.
COPY requirements.txt /tmp/
COPY --from=services pom.xml corporate-ca*.pem /tmp/ca/
USER root
# Le PEM d'entreprise (s'il existe) est d'abord déclaré au système : sans cela apt refuse les dépôts HTTPS derrière un intermédiaire TLS.
RUN if [ -f /tmp/ca/corporate-ca.pem ]; then cp /tmp/ca/corporate-ca.pem /usr/local/share/ca-certificates/corporate-ca.crt && update-ca-certificates; fi \
 && apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps && rm -rf /var/lib/apt/lists/*
USER airflow
ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 SPARK_PACKAGES="io.delta:delta-spark_2.13:4.0.1,org.apache.hadoop:hadoop-aws:3.4.1"
RUN if [ -f /tmp/ca/corporate-ca.pem ]; then PIP_CERT=/tmp/ca/corporate-ca.pem SSL_CERT_FILE=/tmp/ca/corporate-ca.pem REQUESTS_CA_BUNDLE=/tmp/ca/corporate-ca.pem pip install --no-cache-dir --cert /tmp/ca/corporate-ca.pem -r /tmp/requirements.txt; else pip install --no-cache-dir -r /tmp/requirements.txt; fi
# Dépendances Spark (Delta, S3A) résolues UNE FOIS à la construction dans /opt/ivy : l'exécution d'un rapport n'a pas besoin d'Internet.
USER root
RUN mkdir -p /opt/ivy && chown airflow:root /opt/ivy
USER airflow
RUN printf 'from pyspark.sql import SparkSession\nSparkSession.builder.master("local[1]").config("spark.jars.ivy","/opt/ivy").config("spark.jars.packages","%s").getOrCreate().stop()\n' "$SPARK_PACKAGES" > /tmp/warm.py \
 && python /tmp/warm.py && rm /tmp/warm.py
COPY --chown=airflow:root webserver_config.py /opt/airflow/webserver_config.py
