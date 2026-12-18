# Lancer ReLoop Market sous Windows

Commandes PowerShell, à exécuter **à la racine du dépôt de travail** (le dossier qui contient `docker-compose.yml`, `start-backend.ps1` et votre `.env`).

> **Une seule copie à la fois.** Tous les clones utilisent le même nom de projet Docker (`reloop-market`), donc les mêmes conteneurs et les mêmes volumes. Ne lancez pas la pile depuis la copie de publication : elle n'a pas de `.env`, en générerait un avec de nouveaux mots de passe, qui ne correspondraient plus aux bases existantes.

**Dans la colonne « Statut » :** « exécutée » = lancée pendant ce chantier sur ce poste ; « inspectée » = lue dans le script, non lancée.

## 1. Prérequis

| Outil | Version utilisée | Remarque |
|---|---|---|
| Docker Desktop | 29.9 (Compose 5.6) | démarré avant toute commande ; prévoir de la mémoire (Flink ≈ 2,8 Go, Airflow ≈ 1,4 Go en plus) |
| Python | 3.12 | `python` accessible dans le terminal |
| Node.js | 24 (22 minimum) | pour les deux applications web |
| Git | — | |
| Ollama | — | optionnel, pour l'assistant : `ollama pull llama3.2` et `ollama pull bge-m3`, puis `ollama serve` |

JDK local non nécessaire : les services Java sont construits dans Docker. Derrière un antivirus qui intercepte le TLS, `pip` et les images Docker ont besoin du certificat de votre autorité (variable `PIP_CERT`, fichier `Backend/services/corporate-ca.pem` non versionné) ; jamais `--trusted-host`.

Si PowerShell refuse un script : `powershell -ExecutionPolicy Bypass -File .\start-backend.ps1`.

## 2. Configuration initiale

```powershell
python scripts/setup.py
```

Crée `.env` avec des secrets générés localement, sans les afficher ; un `.env` existant est conservé. Les scripts de lancement le font aussi. Ne copiez jamais son contenu dans un message ou un fichier versionné. Statut : **exécutée** (par `up.py`).

Limite connue : les variables `FOUNDRY_*` vides reçoivent elles aussi une valeur aléatoire ; laissez-les vides si vous n'utilisez pas Azure.

## 3. Lancer

| But | Commande | Statut |
|---|---|---|
| Backend complet (images construites, données de démonstration) | `.\start-backend.ps1` | **exécutée** |
| Redémarrer sans reconstruire ni recharger les données (après un redémarrage du PC) | `python scripts/up.py --backend --no-build --no-seed` | **exécutée** |
| Frontend seul (boutique et back-office ; le backend doit tourner) | `.\start-frontend.ps1` | **exécutée** |
| Ensemble (backend puis applications) | `.\start-full.ps1` | inspectée |
| Reconstruire un seul service après une modification | `docker compose --profile core build assistant-service` puis `docker compose --profile core up -d --no-deps --no-build assistant-service` | **exécutée** |

**Sur une installation existante, après la mise à jour du 2026-12-17** (bibliothèque d'images, référentiels, nouvelles photos) : lancer `.\start-backend.ps1` puis `.\start-frontend.ps1`, sans `--no-build` ni `--no-seed`, pour reconstruire les images, appliquer les migrations et le schéma MongoDB et associer les nouvelles photos. Les images et caractéristiques saisies à la main au back-office ne sont pas modifiées. Statut : **exécutée** le 2026-12-17 (codes de sortie 0).

**Après la mise à jour du 2026-12-18** (catalogue sans connexion, français/anglais, profil) : lancer `.\start-backend.ps1` puis `.\start-frontend.ps1` (migration `V7` des préférences, images reconstruites). Statut : **exécutée** (code de sortie 0).

**Pages de connexion en français/anglais sur un Keycloak déjà installé** : le fichier du realm n'est importé qu'au premier démarrage. Dans la console d'administration (http://localhost:18080), realm `reloop` > « Realm settings » > « Localization » : activer l'internationalisation, langues `fr` et `en`, français par défaut. Le réglage a été appliqué sur ce poste par l'API d'administration (**exécuté**) ; les clics dans la console sont **non exécutés**. N'utilisez pas `scripts/keycloak_reimport.py` pour cela : il supprime le realm, donc les comptes inscrits.

**Limites à connaître** : « Mot de passe oublié » affiche un message de confirmation mais **aucun e-mail n'est envoyé** (aucun serveur d'envoi configuré dans Keycloak) ; l'adresse e-mail d'un compte inscrit n'est pas vérifiée.

`start-backend.ps1` accepte les options de `up.py` (`--no-build`, `--no-seed`, `--rebuild`) ; `start-all.ps1` ne les transmet pas.

### Profils

`start-backend.ps1` et `start-full.ps1` les activent tous. Pour un lancement plus léger avec `python scripts/up.py` (statut : inspecté) :

| Option de `up.py` | Profils | Contenu |
|---|---|---|
| aucune | `core` | PostgreSQL, MongoDB, Keycloak, passerelle, services métier, assistant |
| `--data` | `core`, `data` | + Kafka, Spark, MinIO, insights, alertes, notifications, Mailpit |
| `--flink` | + `flink` | + job Flink des alertes de stock |
| `--orchestration` | + `orchestration` | + Airflow (rapport hebdomadaire) |
| `--backend` | tous, avec `observability` | + Prometheus, Grafana, Tempo |

Sur ce poste, la règle « stock bas » appartient à **Flink** : sans le profil `flink`, ces alertes ne sont pas produites. La supervision (`observability`) n'est activée que par `--backend` ou `--all`. Le profil `stripe-stub` (faux Stripe) n'est lancé par aucun script.

## 4. Adresses

| Outil | Adresse | Connexion |
|---|---|---|
| Boutique (client) | http://localhost:8081 | compte client |
| Back-office | http://localhost:8082 | compte du personnel ou livreur |
| Passerelle API | http://localhost:18081 | jeton (401 sans connexion : normal) |
| Keycloak | http://localhost:18080 | `KEYCLOAK_ADMIN_USER` / `KEYCLOAK_ADMIN_PASSWORD` |
| Mailpit (e-mails captés) | http://127.0.0.1:18025 | aucune |
| Airflow | http://127.0.0.1:18085 | aucune (ce PC seulement) |
| Flink | http://127.0.0.1:18082 | aucune |
| Spark | http://localhost:14040 | aucune |
| MinIO (console) | http://localhost:19001 | `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` |
| Prometheus | http://localhost:19090 | aucune |
| Grafana | http://localhost:13000 | `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` |

Les noms en majuscules sont des variables de `.env`.

## 5. Comptes de démonstration

| Compte | Rôle | Application |
|---|---|---|
| `customer.a`, `customer.b` | client | boutique |
| `admin.demo` | administration | back-office |
| `catalog.demo` | catalogue | back-office |
| `analyst.demo` | analyse (lecture) | back-office |
| `logistics.demo` | logistique | back-office |
| `sales.demo` | ventes | back-office |
| `courier.a`, `courier.b` | livreur | back-office, « Mes livraisons » |

Le mot de passe de ces comptes est la valeur de `SEED_USER_PASSWORD`. Ouvrez vous-même le fichier pour la lire :

```powershell
notepad .env
```

## 6. Vérifier le démarrage

```powershell
docker compose --profile core --profile data --profile observability --profile orchestration --profile flink ps
```

Les services doivent être `running` (`healthy` pour ceux qui ont un contrôle) ; les travaux d'initialisation (migrations, `*-init`) se terminent avec le code 0. Statut : **exécutée** (32 services en marche le 16/12).

```powershell
curl.exe -s -o NUL -w "%{http_code}" http://localhost:8081/
```

`200` attendu (de même pour 8082, 18080, 18025). Statut : **exécutée**.

## 7. Journaux

```powershell
docker compose --profile core logs --tail 100 assistant-service
```

Remplacez le nom du service (`orders-service`, `api-gateway`, `spark-streaming` avec `--profile data`…). Ajoutez `-f` pour suivre. Statut : **exécutée** (sans `-f`).

## 8. Arrêter sans perdre les données

```powershell
.\stop-all.ps1
```

Arrête et retire les conteneurs, ferme les applications web des ports 8081 et 8082 ; **les volumes, donc les données, sont conservés**. Statut : inspectée.

Pour arrêter sans retirer les conteneurs : `docker compose --profile core --profile data --profile observability --profile orchestration --profile flink stop` (inspectée).

**N'utilisez jamais `docker compose down -v`** : cette option supprime les données.

## 9. Dépannage

- Docker ne répond pas : démarrer Docker Desktop, attendre, relancer.
- « ports are not available » : Windows réserve des plages de ports après un redémarrage ; voir le `README.md`, section dépannage.
- Assistant « indisponible » : lancer `ollama serve` et vérifier `ollama list`.

## Non testé

Linux et macOS, applications natives Android et iOS, lancement sur un autre poste pendant ce chantier.
