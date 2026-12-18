# Guide de démonstration : lancer, se connecter, quoi montrer

Ce guide ne contient **aucun mot de passe**. Les identifiants à copier-coller sont dans `IDENTIFIANTS-DEMO.local.md` (racine du projet, généré par `python scripts/write_demo_credentials.py`, ignoré par git).

## 0. La commande unique (PowerShell)
```powershell
cd "C:\efrei\Data use case\reloop-market"
.\scripts\demo.ps1
```
Elle démarre Docker Desktop si besoin, lance l'application, vérifie les services, charge les données simulées, démarre une **livraison en direct** (10 minutes), ouvre toutes les pages et copie le mot de passe des comptes de démonstration. Variantes : `.\scripts\demo.ps1 -SansDonnees`, `-Minutes 15`, `-SansNavigateur`, `-SansLancement` (si l'application tourne déjà). Si PowerShell refuse : `powershell -ExecutionPolicy Bypass -File .\scripts\demo.ps1`. Pannes : `.\scripts\panne.ps1 -Liste` ([pannes-demo.md](pannes-demo.md)).

## 1. Lancer l'application
1. Démarrer **Docker Desktop** (attendre l'icône « Engine running »). Sans lui, aucune page ne répond.
2. Dans PowerShell, à la racine du projet :
```powershell
powershell -ExecutionPolicy Bypass -File .\start-full.ps1
```
Redémarrage rapide quand les images existent déjà (2 à 3 minutes) :
```powershell
.venv\Scripts\python scripts\up.py --all --no-build --no-seed
```
3. Vérifier que tout répond : `.venv\Scripts\python scripts\health_check.py` (tout doit afficher `OK`).
4. Tout arrêter sans perdre les données : `python scripts/up.py --down`.

## 2. Où se connecter
| Outil | Adresse | Connexion |
|---|---|---|
| Boutique client | http://localhost:8081 | compte client (fichier d'identifiants) |
| Back-office | http://localhost:8082 | compte de l'un des rôles ci-dessous |
| **Grafana** | http://localhost:13000 | identifiant `grafana_admin` ; mot de passe dans le fichier d'identifiants (ligne Grafana). Écran « Email or username » : coller les deux valeurs |
| **Prometheus** | http://localhost:19090 | **aucune** (pas de connexion) |
| **Keycloak** | http://localhost:18080/admin/master/console/ | identifiant `kc_admin` ; mot de passe dans le fichier d'identifiants. Ensuite choisir le royaume **reloop** (menu en haut à gauche) |
| Mailpit (e-mails) | http://127.0.0.1:18025 | aucune |
| Airflow (rapports planifiés) | http://127.0.0.1:18085 | aucune |
| Flink (alertes de stock en continu) | http://127.0.0.1:18082 | aucune |
| MinIO (fichiers du lac) | http://localhost:19001 | `minio_root` + mot de passe du fichier d'identifiants |

## 3. Quoi montrer, par rôle (back-office : http://localhost:8082)
| Rôle (identifiant) | À montrer |
|---|---|
| Client `customer.a` (boutique) | catalogue FR/EN, panier, commande ; **Mailpit** : e-mail « commande confirmée » ; suivi de la commande avec la carte du livreur |
| Livreur `courier.a` (`/courier`) | ses livraisons, « prendre en charge » (déclenche l'e-mail « colis récupéré » dans Mailpit), partage de position, trajet de démonstration |
| Logistique `logistics.demo` | Stock, entrepôts, affectation des livraisons, **Alertes** de stock |
| Analyste `analyst.demo` | **Rapports → Chiffre d'affaires hebdomadaire et mensuel**, tableaux de bord, alertes en lecture seule |
| Administrateur `admin.demo` | tout ; relancer un rapport hebdomadaire ; centre d'alertes avec traitement ; assistant interne |
| Responsable catalogue `catalog.demo` | produits, photos, bibliothèque d'images |
| Commercial `sales.demo` | commandes, réparations, **réparateurs partenaires** (annuaire, suggestions, contact, suivi), plan d'achats |

## 4. Où sont les rapports batch
| Ce que c'est | Où le voir |
|---|---|
| **Rapport hebdomadaire du chiffre d'affaires** (Spark, planifié par Airflow le lundi 08:00 Paris, ou relancé à la main) | Back-office → **Rapports** → onglet « Chiffre d'affaires hebdomadaire » (administrateur, analyste) : chiffres, comparaison, qualité des données, exports **PDF / XLSX / CSV** |
| Chiffre d'affaires **mensuel** | Back-office → Rapports → « Chiffre d'affaires mensuel » (somme des jours des rapports hebdomadaires, couverture indiquée, export CSV) |
| Exécutions du calcul | **Airflow** http://127.0.0.1:18085 → DAG `reloop_weekly_revenue_report` (graphe des tâches, journaux) et `reloop_weekly_revenue_requests` (demandes de relance) |
| Stockage des rapports | PostgreSQL : `analytics.weekly_revenue_reports` (chiffres), `analytics.weekly_report_files` (fichiers PDF/XLSX/CSV), `analytics.weekly_report_publications` (état de publication par cible) ; lac : tables Delta `consumption/weekly_revenue` et `consumption/weekly_revenue_daily` (console MinIO, compartiment **consumption**) |
| E-mail du rapport | Mailpit (destinataires définis par la variable Airflow `reloop_report_recipients`) |
| Rapports de l'**assistant** (jour, semaine, à la demande) | Back-office → Rapports → onglet « Rapports de l'assistant » |
| Contrôle batch du flux | `docker compose --profile core --profile data --profile batch run --rm spark-batch` (rapproche le streaming du batch) |

## 5. Où sont les alertes
| Type | Où le voir |
|---|---|
| **Alertes métier** (stock bas, saturation d'entrepôt, pic de commandes, paiements refusés, panier abandonné) | Back-office → **Alertes** (logistique : stock ; administrateur : tout ; analyste : lecture). Source : table `analytics.alerts` ; incidents et traitements dans `insights-service` |
| Moteur des alertes de stock **en continu** | Flink http://127.0.0.1:18082 (job « alertes ») ; Spark Streaming http://localhost:14040 ; tables Delta `consumption/alerts` |
| **Alertes techniques** (service arrêté, retard du flux, outbox bloquée, tâche Airflow en échec, job Flink arrêté…) | **Grafana → Alerting → Alert rules** : http://localhost:13000/alerting/list (13 règles). Aujourd'hui toutes sont « Normal » |
| Notifications d'équipe | Mailpit (e-mails des alertes) ; abonnements dans le back-office |
| Performances | Grafana → Dashboards : **Santé des services**, **Flux de données**, **Exploitation : worker, Airflow, Flink**, **Ressources consommées**, **Communications entre services et assistant** ; Prometheus http://localhost:19090/targets (20 cibles) et http://localhost:19090/graph |

### Ressources consommées (processeur, mémoire, réseau, disque)
- **Grafana → Dashboards → ReLoop → « ReLoop — Ressources consommées »** : http://localhost:13000/d/reloop-resources : processeur et mémoire par service, part de la mémoire de Docker utilisée, réseau, disque, conteneurs arrêtés, redémarrages. Mesure toutes les 10 s.
- **Prometheus** (http://localhost:19090/graph, sans connexion), à coller dans le champ de requête puis « Execute » :
  - `sum by (service)(reloop_container_cpu_percent)` : processeur par service (100 = un cœur) ;
  - `sort_desc(sum by (service)(reloop_container_memory_bytes))` : mémoire par service ;
  - `sum(reloop_container_memory_bytes) / max(reloop_docker_memory_total_bytes) * 100` : part de la mémoire de Docker utilisée.
- D'où viennent ces mesures : l'exportateur `Backend/observability/docker-stats/exporter.py` (conteneur `docker-stats`) lit Docker par un mandataire en lecture seule (`docker-proxy`). cAdvisor, l'outil habituel, ne reconnaît pas les conteneurs de Docker Desktop (il ne voit que la machine entière), d'où ce choix.
- Les services Java et Python publient aussi leurs propres mesures (mémoire de la JVM, requêtes, latence) : tableau de bord « Santé des services ».

Remarque : la base contient plusieurs milliers d'alertes de stock « actives » créées par les produits de test (références 990500 à 990511 et leurs essais). Ne les supprimez pas à la main (Flink et Spark les recalculent) ; filtrez par type ou gravité pendant la démonstration.

### Communications entre services et assistant
Grafana → « ReLoop — Communications entre services et assistant » (http://localhost:13000/d/reloop-comms) : qui appelle qui et combien d'appels par seconde, les appels **en échec** (délai, injoignable, circuit ouvert), la part d'échec par liaison, l'état des disjoncteurs, la durée des appels, les requêtes et les erreurs 5xx par service, puis la partie **assistant** : questions posées (boutique / personnel), réponses par état, durée d'une réponse, appels au modèle local, outils appelés. Une alerte par e-mail (Mailpit) part si plus d'un quart des appels d'une liaison échouent. **Scénarios complets par rôle** : [scenarios-demo.md](scenarios-demo.md) ; **questions à coller dans l'assistant** : `QUESTIONS-ASSISTANT-DEMO.txt` (racine).

## 6. Paiement : état réel
Le paiement est **simulé** (`RELOOP_PAYMENT_PROVIDER=simulated`) : aucune carte, aucun compte Stripe. Il n'existe donc **aucun tableau de bord Stripe à montrer pour l'instant**. Les paiements se voient dans le back-office (commandes, rapport de chiffre d'affaires). Pour voir de vrais paiements **de test** dans Stripe : voir `docs/runbooks/paiement-stripe-test.md` (compte Stripe gratuit en mode test, clé `sk_test_…` à mettre dans `.env`, puis https://dashboard.stripe.com/test/payments). Cette vérification contre le vrai Stripe n'a **jamais été faite**.

## 7. Provoquer une panne devant le public
[pannes-demo.md](pannes-demo.md) : la commande pour arrêter et relancer chaque composant (service, Spark, Airflow, Flink, Kafka, MinIO, Keycloak), l'alerte et l'e-mail attendus, et ce qu'il ne faut pas faire.

## 8. Si quelque chose ne répond pas
`python scripts/health_check.py` dit ce qui est muet. Docker Desktop arrêté = tout muet. Après un redémarrage du PC : relancer Docker Desktop puis `scripts\up.py --all --no-build --no-seed`.
