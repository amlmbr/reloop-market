# Provoquer une panne en démonstration : comment faire, quoi observer, comment réparer

## Le plus simple : le script PowerShell `scripts/panne.ps1`
À la racine du projet, dans PowerShell :
```powershell
.\scripts\panne.ps1 -Liste                 # tous les composants possibles et ce qu'on observe
.\scripts\panne.ps1 spark arreter          # arrête Spark (alias : commandes, paiement, stock, catalogue, reparations, assistant, spark, airflow, flink, kafka, minio, keycloak, emails, passerelle, grafana)
.\scripts\panne.ps1 spark demarrer         # relance et attend que le composant soit en bonne santé
.\scripts\panne.ps1 -Etat                  # état de tous les conteneurs
.\scripts\panne.ps1 -Reparer               # relance tout ce qui est arrêté (fin de démonstration)
```
Si PowerShell refuse d'exécuter le script : `powershell -ExecutionPolicy Bypass -File .\scripts\panne.ps1 spark arreter`. Le tableau ci-dessous donne les commandes Docker équivalentes.

Toutes les commandes se tapent dans PowerShell, à la racine du projet. Un conteneur s'arrête avec `docker stop <nom>` et revient avec `docker start <nom>` (les données ne sont jamais perdues : elles sont dans des volumes). Noms : `reloop-market-<service>-1`.
**Ordre conseillé devant un public** : 1) ouvrir Grafana (http://localhost:13000/alerting/list) et Mailpit (http://127.0.0.1:18025) ; 2) arrêter ; 3) montrer ; 4) redémarrer ; 5) vérifier avec `python scripts/health_check.py`.
Délais d'alerte : Grafana évalue toutes les 10 s ; « Service hors service » part après 30 s, les autres après 1 minute ; l'e-mail d'équipe arrive dans Mailpit (`plateforme@reloop.example` ou `donnees@reloop.example`) environ 1 à 2 minutes après l'arrêt.

## Aide-mémoire (la panne demandée → la commande)
| On vous demande de faire tomber… | Arrêter | Redémarrer |
|---|---|---|
| un **service métier** (commandes) | `docker stop reloop-market-orders-service-1` | `docker start reloop-market-orders-service-1` |
| le **paiement** | `docker stop reloop-market-payment-service-1` | `docker start reloop-market-payment-service-1` |
| le **stock** | `docker stop reloop-market-stock-service-1` | `docker start reloop-market-stock-service-1` |
| le **catalogue** | `docker stop reloop-market-catalog-service-1` | `docker start reloop-market-catalog-service-1` |
| les **réparations** | `docker stop reloop-market-repairs-service-1` | `docker start reloop-market-repairs-service-1` |
| l'**assistant** | `docker stop reloop-market-assistant-service-1` | `docker start reloop-market-assistant-service-1` |
| **Spark** (traitement en continu) | `docker stop reloop-market-spark-streaming-1` | `docker start reloop-market-spark-streaming-1` |
| **Airflow** (planification) | `docker stop reloop-market-airflow-scheduler-1` | `docker start reloop-market-airflow-scheduler-1` |
| **Flink** (alertes de stock en continu) | `docker stop reloop-market-flink-taskmanager-1` | `docker start reloop-market-flink-taskmanager-1` |
| **Kafka** (bus d'événements) | `docker stop reloop-market-kafka-1` | `docker start reloop-market-kafka-1` |
| **MinIO** (stockage du lac) | `docker stop reloop-market-minio-1` | `docker start reloop-market-minio-1` |
| **Keycloak** (connexion) | `docker stop reloop-market-keycloak-1` | `docker start reloop-market-keycloak-1` |
| le **worker d'e-mails** d'alerte | `docker stop reloop-market-notification-worker-1` | `docker start reloop-market-notification-worker-1` |
| la **passerelle** | `docker stop reloop-market-api-gateway-1` | `docker start reloop-market-api-gateway-1` |

Après un redémarrage, attendre que `docker ps` affiche « (healthy) » : services Java et Python 30 à 60 s, Keycloak environ 60 s, Spark 1 à 2 minutes, MinIO et Kafka 20 à 40 s. Si un conteneur ne revient pas : `docker compose --profile core --profile data --profile observability --profile orchestration up -d <service>`.

## Ce qu'on voit pour chaque panne
**Un service métier (commandes, stock, paiement, catalogue, réparations, assistant)**
- Grafana : alerte **« Service hors service »** (30 s) ; tableau « Santé des services » : le service passe en « HORS SERVICE » ; « Ressources consommées » : conteneur arrêté ; « Communications entre services » : les appels vers lui échouent ou s'arrêtent, disjoncteur à 2 (ouvert) si on passe des commandes.
- Mailpit : e-mail `[TECHNIQUE · plateforme]`.
- Application : une commande avec le **paiement arrêté** reste « en attente de paiement » puis se termine seule au retour du service (réconciliation, stock réservé 30 min) ; avec le **stock** arrêté la commande est refusée proprement ; avec le **catalogue** arrêté le panier signale « catalogue indisponible, réessayez ». Aucune commande n'est perdue ni payée deux fois (clé d'idempotence).
- Retour : `docker start …` ; l'alerte repasse « Normal » en environ 1 minute.

**Spark (traitement en continu)**
- Arrêt : les événements restent dans Kafka (aucune perte, rétention 7 jours). Airflow DAG `reloop_pipeline_monitor` (toutes les 5 minutes) passe en **échec** (« Arrêté ou bloqué ») ; Grafana : alerte **« Pipeline de données bloqué »** puis **« Retard du pipeline »** ; tableau « Flux de données » : le retard Kafka monte ; la page Observabilité du back-office dit « Arrêté ou bloqué ».
- Retour : `docker start reloop-market-spark-streaming-1` : il **rattrape** tout le retard (un message n'est classé que dans une zone, aucun doublon dans `curated`). Compter 1 à 3 minutes. Le retard revient à 0 dans « Flux de données ».
- Ne pas redémarrer Spark pendant qu'un rapport hebdomadaire se calcule (Airflow, onglet « Rapports »).

**Airflow**
- Arrêt de l'ordonnanceur : plus aucune exécution planifiée ; Grafana : alerte **« Ordonnanceur Airflow sans battement »** ; l'interface http://127.0.0.1:18085 reste visible (serveur web séparé : `docker stop reloop-market-airflow-webserver-1` pour la masquer aussi).
- Une **tâche en échec** : déclencher un rapport pour une semaine sans données ou arrêter Spark/MinIO pendant son calcul : le DAG passe en **rouge** (le verdict final fait échouer l'exécution : un rapport invalidé n'est jamais « réussi ») ; alerte « Tâche Airflow en échec ».
- Retour : `docker start reloop-market-airflow-scheduler-1` ; les demandes de relance en attente sont reprises (bail), sans doublon de publication.

**Flink** : `docker stop reloop-market-flink-taskmanager-1` → alerte « Job Flink arrêté » ; les alertes de stock en continu ne se mettent plus à jour (les alertes déjà ouvertes restent) ; au retour, le job reprend depuis son point de reprise.

**Kafka** : `docker stop reloop-market-kafka-1` → les services continuent de fonctionner : les événements s'accumulent dans l'**outbox** de chaque service (alerte **« Événements bloqués dans l'outbox »** après 1 minute) et sont publiés au retour de Kafka, une seule fois. Spark et Flink s'arrêtent de recevoir.

**MinIO (lac)** : `docker stop reloop-market-minio-1` → Spark et les rapports échouent à écrire ; les photos de produits disparaissent ; au retour tout reprend. **Keycloak** : plus aucune connexion (les sessions déjà ouvertes tiennent jusqu'à l'expiration du jeton, quelques minutes) ; au retour, reconnexion normale. **Worker d'e-mails** : alerte « Worker de notifications arrêté » ; les e-mails d'alerte restent en file et partent au retour.

## À ne pas faire en démonstration
- `docker stop reloop-market-postgres-1` ou `mongo` : tout tombe, y compris l'alerte par e-mail ; réservé à un essai hors public. Retour : `docker start` puis attendre 1 minute avant les services.
- `docker compose down -v` : **supprime les données**. Pour tout arrêter proprement : `python scripts/up.py --down`.
- Ne pas stopper Grafana, Prometheus ou Mailpit si l'on veut montrer l'alerte.
- Après la démonstration : `python scripts/health_check.py` doit afficher tout `OK` ; sinon relancer `.venv\Scripts\python scripts\up.py --all --no-build --no-seed`.

## Montrer la panne sans rien arrêter
Les tests le font : `tests/integration/data/test_observability.py` (arrêt du paiement et alerte Grafana), `tests/integration/data/test_pipeline.py` et `test_gateway_chain.py` (Kafka et Spark arrêtés puis repris sans perte ni doublon). Résultats : `docs/evidence/`.
