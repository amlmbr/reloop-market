# Durabilité du lac : sauvegarde, rétention, démonstration et production

Statut : politique **écrite** ; la sauvegarde et la restauration isolée sont exécutables par `scripts/lake_backup_restore.py` (résultats mesurés : dernier compte rendu `docs/evidence/lake-backup-restore-*.md`, voir le rapport de clôture). Procédures pas à pas : `docs/runbooks-lac.md`.

## 1. Ce qui est sauvegardé, et ce qui ne l'est pas
| Élément | Sauvegardé par | Remarque |
|---|---|---|
| PostgreSQL `reloop` (services, `analytics`, rapports et leurs fichiers PDF/CSV/XLSX, offsets, front de progression) | `pg_dump -Fc` | rôles **sans mots de passe** (`pg_dumpall --globals-only --no-role-passwords`) |
| PostgreSQL `keycloak` (comptes inscrits) | `pg_dump -Fc`, dossier `sensitive/` | contient des empreintes de mots de passe : **chiffrer ou garder hors ligne** |
| MongoDB `reloop_catalog` (catalogue, bibliothèque d'images avec crédits et licences) | `mongodump` | — |
| MinIO : `raw`, `staging`, `curated`, `consumption` (Parquet, `_delta_log`, checkpoints) | `mc mirror` avec le compte **lecture seule** `lake_backup`, flux Spark **arrêté proprement** pendant la copie | une copie d'une table Delta en cours d'écriture n'est pas une restauration validée |
| MinIO `product-images` (médias) | `mc mirror` avec le compte `images_backup` | compartiment séparé du lac |
| Manifeste | `manifest.json` | SHA-256 de chaque fichier, version de chaque table Delta, offsets ingérés et traités, empreintes de tables, SHA du code |
| **Secrets** (`.env`, clés) | **circuit séparé** : `scripts/backup_secrets.ps1` | jamais dans la sauvegarde des données ; la clé `PSEUDO_KEY` doit être conservée aussi longtemps qu'il existe des données qui portent son identifiant |
| Kafka | **non sauvegardé** | rétention de 7 jours : ce qui n'est pas dans `raw` à l'expiration est **perdu** |
| Volumes Docker bruts | **non copiés** | on sauvegarde par les services, jamais en copiant des fichiers de base en marche |

## 2. Restauration (toujours sur une cible isolée)
`scripts/lake_backup_restore.py` restaure dans des conteneurs jetables sur un réseau dédié, **sans toucher aux volumes de travail**, puis vérifie : empreintes de tous les fichiers, lignes PostgreSQL, tables Delta lisibles **à la version du manifeste**, checkpoints présents, offsets, rapports et fichiers d'export, médias référencés par MongoDB, crédits et licences. Il mesure le **RTO** (durée de restauration de ce jeu de données) ; le **RPO** est l'intervalle entre deux sauvegardes (à planifier) plus la pause de capture (durée publiée dans le manifeste).

## 3. Rétention et suppression par zone (conséquences Delta)
| Zone | Rôle | Politique | Conséquence |
|---|---|---|---|
| `raw` | seule archive des messages Kafka (au-delà de 7 jours) | **aucune suppression automatique** ; archivage à froid décidé par l'organisation | un `VACUUM` ne supprime que des fichiers déjà remplacés ; ne jamais appliquer de durée de vie (TTL) aveugle |
| `staging`, `curated` | reconstruisibles depuis `raw` | `OPTIMIZE` régulier ; `VACUUM` avec rétention **≥ 30 jours** | le time travel s'arrête à la rétention ; un rapport hebdomadaire note la version `curated` lue : garder cette version tant que le rapport doit être rejouable |
| `consumption` | reconstruisible depuis `curated` | `VACUUM` avec rétention de 7 jours | — |
| `_checkpoints` | reprise du flux | **jamais** de TTL ; sauvegardés avec leur zone | un checkpoint sans ses données (ou l'inverse) est une incohérence : voir le runbook de reset |
| `product-images` | médias | aucune suppression automatique ; les médias partagés et crédits ne sont jamais supprimés par le nettoyage | suppression d'une image = acte explicite du back-office (avec contrôle des références) |

## 4. Démonstration mono-hôte et production
| Sujet | Démonstration (ce poste) | Cible de production proposée (non installée) |
|---|---|---|
| Kafka | 1 broker, réplication 1 : **pas de haute disponibilité** | 3 brokers, réplication 3, `min.insync.replicas=2`, TLS + SASL, 2 zones de disponibilité |
| MinIO | 1 serveur, 1 volume : **pas de haute disponibilité** | mode distribué (au moins 4 nœuds, codage d'effacement), versionnement, **réplication de compartiments vers un second site**, TLS, chiffrement |
| PostgreSQL | 1 instance | primaire + réplique, **archivage WAL (PITR)** vers un stockage distant, sauvegardes chiffrées |
| MongoDB | 1 instance | replica set de 3 membres |
| Airflow, Spark | 1 conteneur chacun | planificateur et exécuteur séparés ; Spark lourd isolé du planificateur |
| Domaines de panne | une seule machine | nœuds répartis sur au moins deux zones ; stockage de sauvegarde **hors du domaine de panne** |
| Sauvegarde « hors hôte » | copie dans un autre dossier (`--offsite-dir`) | stockage objet distant, copie immuable (verrouillage d'objets), test de restauration périodique |

Rien de tout cela n'est installé « la veille de la soutenance » : c'est une feuille de route motivée par les domaines de panne actuels.
