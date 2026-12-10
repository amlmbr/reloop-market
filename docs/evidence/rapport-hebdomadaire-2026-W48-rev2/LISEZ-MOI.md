# Exemple de rapport hebdomadaire vérifié — semaine 2026-W48 (révision 2)

Fichiers tels que stockés en base (table `weekly_report_files`), avec leur empreinte SHA-256 (`SHA256SUMS.txt`). Les chiffres viennent du calcul Spark lancé par Airflow ; les trois fichiers ont ensuite été **régénérés une fois** à partir de ces mêmes chiffres stockés avec la mise en page finale du PDF (le graphique et son tableau ne sont plus séparés), puis relus (PDF rendu, XLSX rouvert, CSV réanalysé) avant d'être réécrits en base.
La révision 2 REMPLACE la révision 1 de la même semaine : la première avait rattaché des paiements à de mauvaises commandes (numéros réutilisés après remise à zéro de la base de développement).
Montants simulés ou en mode test : aucun encaissement réel. Le recalcul indépendant en Python pur égale ces chiffres : `tests/integration/data/test_weekly_report.py::test_every_published_amount_equals_an_independent_recalculation`.
Rejeu : `docker exec reloop-market-airflow-scheduler-1 airflow dags trigger reloop_weekly_revenue_report --conf '{"week_start":"2026-11-23"}'`.
