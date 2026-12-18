# Spark 4.0.5 (Scala 2.13, Java 21) + Delta Lake 4.0.1 (couple officiel Spark 4.0.x / Delta 4.0.x, docs.delta.io/releases)
# + connecteur Kafka du même numéro que Spark + S3A (hadoop-aws 3.4.1 = version Hadoop embarquée par Spark 4.0).
# Les dépendances sont résolues UNE FOIS à la construction (cache Ivy dans /opt/ivy) : le démarrage n'a pas besoin d'Internet.
FROM apache/spark:4.0.5-scala2.13-java21-python3-ubuntu
USER root
ARG PACKAGES="io.delta:delta-spark_2.13:4.0.1,org.apache.spark:spark-sql-kafka-0-10_2.13:4.0.5,org.apache.hadoop:hadoop-aws:3.4.1"
ENV PACKAGES=${PACKAGES} PYSPARK_PYTHON=python3
RUN apt-get update && apt-get install -y --no-install-recommends python3-pip && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir "psycopg[binary]==3.2.9"
WORKDIR /app
COPY warmup.py ./
RUN mkdir -p /opt/ivy && chown -R spark:spark /opt/ivy /app
USER spark
RUN /opt/spark/bin/spark-submit --master local[1] --conf spark.jars.ivy=/opt/ivy --packages "$PACKAGES" /app/warmup.py
# Le code du pipeline vient APRÈS la résolution des dépendances : le modifier ne retélécharge rien.
# Le module de pseudonymisation doit être importable par les processus Python de Spark (fonctions utilisateur) : /app dans PYTHONPATH.
ENV PYTHONPATH=/app
COPY --chown=spark:spark pseudonym.py offsets.py saturation.py cart_abandonment.py pipeline.py batch.py snapshot.py ./
EXPOSE 4040
ENTRYPOINT ["/bin/bash", "-c", "exec /opt/spark/bin/spark-submit --master local[${SPARK_CORES:-3}] --driver-memory ${SPARK_DRIVER_MEMORY:-2g} --conf spark.jars.ivy=/opt/ivy --conf spark.ui.port=4040 --packages \"$PACKAGES\" /app/pipeline.py"]
