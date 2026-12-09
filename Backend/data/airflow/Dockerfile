FROM apache/airflow:2.10.5-python3.12
# Image officielle d'Apache Airflow, complétée par le client Kafka (même version que le relais de l'outbox). Les DAGs et le contrat d'événements sont montés en lecture seule par Compose.
# Derrière un intermédiaire TLS d'entreprise : déposer le PEM des autorités racine à côté du Dockerfile sous le nom `corporate-ca.pem`
# (jamais versionné : voir .gitignore) ; sans ce fichier, pip utilise les autorités par défaut.
COPY requirements.txt corporate-ca*.pem /tmp/
RUN if [ -f /tmp/corporate-ca.pem ]; then pip install --no-cache-dir --cert /tmp/corporate-ca.pem -r /tmp/requirements.txt; else pip install --no-cache-dir -r /tmp/requirements.txt; fi
COPY --chown=airflow:root webserver_config.py /opt/airflow/webserver_config.py
