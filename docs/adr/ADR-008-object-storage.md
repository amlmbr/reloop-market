# ADR-008 — Stockage objet : MinIO compilé depuis ses sources

**Statut** : acceptée avec réserve — **Volet** : 4 — **Exigence** : zones raw / staging / curated / consumption

## Contexte
Le sujet demande un stockage objet S3 à quatre zones (MinIO). Le 2026-11-03, **aucune image officielle n'est tirable** : Docker Hub (`minio/minio`) répond « dépôt introuvable »
et Quay (`quay.io/minio/minio`) ne contient plus les manifestes (`no such manifest`, y compris pour des versions de 2025 connues). Le dépôt GitHub reste cloné et étiqueté jusqu'à `RELEASE.2025-10-15T17-29-55Z`.

## Options
| Option | Pour | Contre |
|---|---|---|
| **Compiler MinIO (et `mc`) à une version épinglée** | c'est bien MinIO, compatible S3 prouvé avec Delta/S3A ; reproductible | pas de correctifs de sécurité futurs ; temps de construction (~5 min) |
| Autre magasin S3 (RustFS, SeaweedFS) | maintenu | compatibilité Delta sur S3A non éprouvée ici ; s'écarte du sujet |
| Disque local (`file://`) | trivial | n'est pas du stockage objet ; ne démontre pas S3A |

## Décision
Compiler **MinIO `RELEASE.2025-10-15T17-29-55Z`** et **`mc` `RELEASE.2025-08-13T08-35-41Z`** dans une image multi-étapes (`Backend/data-platform/minio/Dockerfile`, Go 1.26).
Un **utilisateur de pipeline** limité aux quatre zones (politique `reloop-pipeline`) est créé à l'initialisation : Spark n'utilise jamais le compte racine.

## Conséquences
- **Version figée et non maintenue en amont** : acceptable pour un projet pédagogique local, à **remplacer** (ou à remplacer par un service S3 géré) avant tout usage réel. Un nouvel ADR devra trancher.
- Console MinIO sur `127.0.0.1:19001` (identifiants de `.env`).
- Le reste de la plateforme ne dépend que du protocole S3 : changer de magasin ne touche que la configuration S3A et l'image.
