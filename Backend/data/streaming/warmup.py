"""Exécuté une seule fois à la construction de l'image : force la résolution et le téléchargement des dépendances (cache Ivy)."""
from pyspark.sql import SparkSession

spark = SparkSession.builder.appName("warmup").getOrCreate()
print("warmup ok, lignes :", spark.range(3).count())
spark.stop()
