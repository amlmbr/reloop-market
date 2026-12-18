# minio : stockage objet du lac de données

**Rôle** : stockage compatible S3 des tables Delta du lac. Quatre zones (ADR-008) : `raw` (brut, jamais modifié), `staging` (normalisé, qualité, quarantaine), `curated` (propre, dédoublonné, source de vérité) et `consumption` (agrégats).

| | |
|---|---|
| Accès | API `http://127.0.0.1:19000`, console http://127.0.0.1:19001 (identifiants dans `.env`, jamais affichés) |
| Profil | `data` |
| Contenu | `Dockerfile` (MinIO **compilé depuis les sources** : aucune image officielle n'est tirable ici, ADR-008), `init.sh` (création des zones et des comptes), `pipeline-policy.json` (droits du compte du pipeline : lecture et écriture des zones, rien d'autre) |

Le pipeline Spark et les jobs batch utilisent un **compte dédié** à droits limités ; le compte administrateur n'est jamais utilisé par les applications.

## Vue d'ensemble
**Pourquoi MinIO** : stockage objet **compatible S3** en local, donc le même code que sur un vrai S3. Il porte le lac (zones `raw`, `staging`, `curated`, `consumption`, points de reprise) et les photos de produits. **Comptes séparés par usage** (pipeline, reporting, maintenance, sauvegarde du lac, sauvegarde des images), avec des politiques à moindre privilège : l'initialisation **échoue** si une politique ne s'attache pas.

## Compartiment des photographies de produits (ADR-038)
Un cinquième compartiment, **`product-images`**, héberge les photographies envoyées depuis le back-office. Il est **séparé des quatre zones du lac** : compte dédié `catalog_images` (`images-policy.json` : lecture, écriture, suppression sur `product-images/*` seulement), utilisé uniquement par `catalog-service`. Le compte du pipeline n'y a aucun droit, et le compte des images n'en a aucun sur les zones du lac (testé : `AccessDenied` dans les deux sens). Variables : `MINIO_IMAGES_ACCESS_KEY` et `MINIO_IMAGES_SECRET_KEY` (le secret est généré par `python scripts/setup.py`, jamais affiché). `init.sh` est rejouable sans effet sur l'existant.

Voir ADR-008, ADR-038 et `docs/runbooks/data-platform.md`.

## Comptes séparés (audit, 2026-12-18)
`spark_pipeline` (flux : lit/écrit les 4 zones), `lake_reporting` (rapports : lit les 4 zones, écrit `consumption`), `lake_maintenance` (staging, curated, consumption ; non branché par défaut), `lake_backup` (lecture seule du lac), `catalog_images`, `images_backup` (lecture seule des images). `init.sh` **échoue** si une politique n'est pas attachée (plus de `|| true`) ; test : `tests/integration/data/test_minio_identities.py`.
