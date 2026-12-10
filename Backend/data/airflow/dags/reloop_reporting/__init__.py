"""Rapport hebdomadaire du chiffre d'affaires (ADR-035) : périodes, définitions, calcul Spark, exports et publication.

Ce paquet est volontairement léger : la logique qui doit être testée sans Airflow ni Spark (périodes, comparaison, exports) est en Python pur ;
le calcul Spark et l'accès à la base sont isolés dans leurs propres modules."""
