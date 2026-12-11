# Démarrage rapide : tout lancer, pas à pas

> **Le plus simple** : `start-all.ps1` (Windows) ou `./start-all.sh` à la racine lance tout ; `python scripts/up.py --backend` et `python scripts/up.py --frontend` lancent chaque moitié. Voir le [README](../../README.md#lancer-le-projet). Le détail ci-dessous explique chaque étape.

Trois façons de démarrer selon ce que vous voulez voir. Tous les ports sont liés à `127.0.0.1`.

| Je veux… | Voie | Temps (première fois) |
|---|---|---|
| **seulement les bases avec le jeu de données** (sans installer PostgreSQL/MongoDB) | **A. Images de démonstration** | ~1 min |
| **toute la plateforme** : boutique, back-office, services, Kafka, Spark, Grafana | **B. Plateforme complète** | ~25–40 min (construction des images) |
| modifier l'interface avec rechargement à chaud | **C. Mode développement** | + 1 min |

## A. Bases de démonstration (PostgreSQL + MongoDB déjà remplies)
```bash
docker load -i Backend/data/database/demo/dist/reloop-demo-images.tar.gz     # si vous avez reçu le fichier ; sinon : python scripts/build_demo_images.py
docker compose -f Backend/data/database/demo/dist/compose.demo.yaml up -d
```
PostgreSQL `postgresql://postgres:reloop_demo@127.0.0.1:55433/reloop` · MongoDB `mongodb://reloop_demo:reloop_demo@127.0.0.1:57018/reloop_catalog?authSource=admin`.
Contenu, requêtes d'exemple et avertissements : `Backend/data/database/demo/README-DEMO.md`. Ces mots de passe sont publics : démonstration locale uniquement.
> Vos installations locales de PostgreSQL / MongoDB ne sont pas touchées : les images utilisent les ports 55433 et 57018 (le projet complet : 55432 et 57017).

## B. Plateforme complète
**Prérequis** : Docker Desktop démarré (≥ 8 Go de mémoire alloués), Node ≥ 22.13, Python 3.12.

```bash
# 1. secrets locaux aléatoires (jamais versionnés) → .env
python scripts/setup.py

# 2. outils de test et de seed
python -m venv .venv
.venv/Scripts/python -m pip install -r Backend/data/database/requirements.txt          # Linux/macOS : .venv/bin/python
npm install

# 3. tout démarrer (bases, migrations, Keycloak, 7 services, Kafka, Spark, MinIO, Prometheus, Grafana…)
docker compose --profile core --profile data --profile observability up -d --build

# 4. jeu de données synthétique (une seule fois, quand postgres et mongo sont « healthy »)
.venv/Scripts/python Backend/data/database/seeds/seed.py

# 5. interfaces web (build de production servi en statique sur les origines autorisées par Keycloak)
npm run export:web -w @reloop/customer
npm run export:web -w @reloop/admin
npx serve -s Frontend/apps/customer/dist -l 8081        # terminal 2
npx serve -s Frontend/apps/admin/dist -l 8082           # terminal 3
```
`core` seul suffit pour les bases, Keycloak, les services métier et la gateway ; `data` ajoute Kafka, le relais d'outbox, Spark, MinIO et insights-service ; `observability` ajoute Prometheus, Grafana et les traces.

**Trois lanceurs** (Windows `.ps1`, Git Bash et Linux `.sh`, à la racine) : `start-backend` (tout le Backend, Airflow et Flink compris), `start-frontend` (boutique 8081 et back-office 8082, Backend déjà lancé) et `start-full` (les deux). Ils appellent `scripts/up.py` ; arrêt : `stop-all`.

**Pile complète du chantier alertes / Lambda / rapport** (à utiliser pour tout ce qui touche Flink, Airflow, les e-mails d'alerte et le rapport hebdomadaire) :
```bash
docker compose --profile core --profile data --profile observability --profile orchestration --profile batch --profile flink up -d --build
```
| Profil | Ajoute | Pourquoi |
|---|---|---|
| `orchestration` | Airflow (planificateur, serveur web : http://127.0.0.1:18085) et le collecteur StatsD des mesures Airflow | rapport hebdomadaire (lundi 08:00 Europe/Paris), contrôles, supervision d'Airflow |
| `flink` | JobManager et TaskManager Flink (interface http://127.0.0.1:18082) | **Flink est propriétaire de l'alerte de stock bas** : sans ce profil, aucune alerte de stock bas n'est ouverte |
| `batch` | jobs à la demande `spark-snapshot` et `spark-batch` (ne démarrent pas seuls) | instantané pour Flink, consolidation des vues provisoires |

Premier démarrage de Flink (ou instantané absent) : publier d'abord l'instantané, `docker compose --profile core --profile data --profile batch run --rm spark-batch` n'est pas ce qu'il faut ici, c'est `spark-snapshot` :
```bash
docker compose --profile core --profile data --profile batch run --rm spark-snapshot
```
Les e-mails (alertes métier, alertes techniques par équipe, rapports) vont **uniquement** au serveur de capture Mailpit : http://127.0.0.1:18025. Détails : `docs/runbooks/flink-alertes.md`, `alertes-et-notifications.md`, `rapport-hebdomadaire.md`.
**Toujours passer `--profile core`** avec les autres profils. Pour les traces, mettre `OTEL_ENABLED=true` dans `.env` puis recréer les services Java.
Derrière un intermédiaire TLS d'entreprise : voir `docs/runbooks/repairs.md` (fichier `corporate-ca.pem`).

### Adresses
| Interface | URL | Accès |
|---|---|---|
| **Boutique client** | http://localhost:8081 | compte `customer.a` / `customer.b` |
| **Back-office** | http://localhost:8082 | `admin.demo`, `sales.demo`, `logistics.demo`, `analyst.demo`, `catalog.demo` |
| Grafana | http://localhost:13000 | `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` de `.env` |
| Console MinIO | http://localhost:19001 | `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` de `.env` |
| Keycloak (administration) | http://localhost:18080 | `KEYCLOAK_ADMIN_USER` / `KEYCLOAK_ADMIN_PASSWORD` de `.env` |
| API gateway | http://localhost:18081 | jeton Keycloak |
| Prometheus · Spark UI | http://localhost:19090 · http://localhost:14040 | — |

Mot de passe de tous les comptes de démonstration : la variable `SEED_USER_PASSWORD` de `.env` (aléatoire, propre à votre poste). **Ne la copiez jamais dans un fichier versionné.**

### Vérifier que tout va bien
```bash
docker compose --profile core --profile data --profile observability --profile orchestration --profile flink ps   # tout « healthy » ou « Up »
.venv/Scripts/python -m pytest tests/integration/db tests/contract -q              # bases et contrats (rapide)
```
Suite complète des tests et temps attendus : `AGENTS.md`.

### Démonstrations utiles
```bash
python Backend/data/event-generator/generate.py --scenario chaos --orders 40     # événements synthétiques : doublons, retards, invalides
python scripts/reset_data_platform.py --yes                                      # remet Kafka / MinIO / analytics à zéro (garde les données métier)
docker compose --profile core --profile data --profile batch run --rm spark-batch   # réconciliation batch vs streaming et consolidation du stock (rapport en lecture seule ; CONSOLIDATE_APPLY=true pour corriger)
python Backend/data/catalog/gen_catalog.py                                      # catalogue de données généré
```

### Arrêter / nettoyer
```bash
docker compose --profile core --profile data --profile observability --profile orchestration --profile flink down        # arrête, garde les données (volumes)
docker compose --profile core --profile data --profile observability --profile orchestration --profile flink down -v     # arrête ET efface toutes les données (jamais sans accord)
```

## C. Mode développement (rechargement à chaud)
Pile démarrée comme en B (étapes 1 à 4), puis :
```bash
npm run web -w @reloop/customer        # http://localhost:8081
npm run web -w @reloop/admin           # http://localhost:8082
```

## Dépannage
| Symptôme | Cause / remède |
|---|---|
| `depends on undefined service` | oubli de `--profile core` |
| connexion impossible depuis le navigateur | utiliser **exactement** `http://localhost:8081` / `:8082` (origines déclarées dans Keycloak et la gateway) |
| Docker Desktop ne démarre pas (« Inference manager … dockerInference ») | renommer `%LOCALAPPDATA%\Docker\run` en `run.bak3`, relancer Docker Desktop ; ne jamais choisir « Reset to factory defaults » |
| port déjà utilisé | modifier la variable correspondante de `.env` (`POSTGRES_PORT`, `GATEWAY_PORT`, …) |
| client Kafka qui ne se connecte pas (Windows) | utiliser `127.0.0.1:19092`, pas `localhost` |
| nouveau client Keycloak non reconnu | `python scripts/keycloak_reimport.py --yes` (supprime puis réimporte le realm local) |
