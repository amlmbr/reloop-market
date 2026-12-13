"""Sonde Spark (ADR-039) : une fenêtre de session de 30 minutes avec watermark s'émet-elle quand le temps passe SANS nouvel événement ?

Reproduit seul, hors pile ReLoop (Spark local, source fichiers, sortie mémoire), à lancer avec spark-submit de l'image du pipeline :
  docker run --rm --entrypoint /opt/spark/bin/spark-submit -v <dossier de ce script>:/probe reloop-spark-streaming:4.0.5 --master local[1] --driver-memory 768m /probe/session_window_probe.py

Étapes : (1) un panier daté d'il y a 2 h ; (2) le temps passe, aucun événement ; (3) un événement RÉCENT d'un autre client arrive. Ce que la sonde affiche est une mesure
pour CETTE configuration (Spark 4.0, mode append, watermark de 1 minute sur le temps d'événement, déclenchement toutes les 2 s) ; elle ne dit rien d'une autre configuration."""
import json
import os
import shutil
import tempfile
import time
from datetime import datetime, timedelta, timezone

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.builder.master("local[1]").appName("session-window-probe").config("spark.sql.shuffle.partitions", "2").config("spark.ui.enabled", "false").getOrCreate()
spark.sparkContext.setLogLevel("ERROR")
root = tempfile.mkdtemp()
src = os.path.join(root, "in")
os.makedirs(src)


def drop(name: str, customer: str, at: datetime) -> None:
    with open(os.path.join(src, name), "w", encoding="utf-8") as f:
        f.write(json.dumps({"customer": customer, "ts": at.strftime("%Y-%m-%d %H:%M:%S"), "items": 2}) + "\n")


def sessions() -> list[str]:
    return sorted(r.customer for r in spark.sql("SELECT customer FROM sessions").collect())


now = datetime.now(timezone.utc).replace(tzinfo=None)
stream = (spark.readStream.schema("customer string, ts timestamp, items int").json(src)
          .withWatermark("ts", "1 minute").groupBy("customer", F.session_window("ts", "30 minutes")).agg(F.max("items").alias("items")))
q = stream.writeStream.queryName("sessions").format("memory").outputMode("append").trigger(processingTime="2 seconds").start()

drop("a.json", "A-panier-il-y-a-2h", now - timedelta(hours=2))
time.sleep(15)
step1 = sessions()
time.sleep(45)                       # le temps passe (mur), aucun nouvel événement
step2 = sessions()
drop("b.json", "B-evenement-recent", now)
time.sleep(15)                       # un événement récent fait avancer le watermark
step3 = sessions()
q.stop()
shutil.rmtree(root, ignore_errors=True)
print(json.dumps({"1_apres_le_panier_ancien": step1, "2_apres_45_s_sans_evenement": step2, "3_apres_un_evenement_recent": step3}, ensure_ascii=False))
