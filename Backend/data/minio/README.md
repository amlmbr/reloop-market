# minio : stockage objet du lac de données

**Rôle** : stockage compatible S3 des tables Delta du lac. Quatre zones (ADR-008) : `raw` (brut, jamais modifié), `staging` (normalisé, qualité, quarantaine), `curated` (propre, dédoublonné, source de vérité) et `consumption` (agrégats).

| | |
|---|---|
| Accès | API `http://127.0.0.1:19000`, console http://127.0.0.1:19001 (identifiants dans `.env`, jamais affichés) |
| Profil | `data` |
| Contenu | `Dockerfile` (MinIO **compilé depuis les sources** : aucune image officielle n'est tirable ici, ADR-008), `init.sh` (création des zones et des comptes), `pipeline-policy.json` (droits du compte du pipeline : lecture et écriture des zones, rien d'autre) |

Le pipeline Spark et les jobs batch utilisent un **compte dédié** à droits limités ; le compte administrateur n'est jamais utilisé par les applications.

Voir ADR-008 et `docs/runbooks/data-platform.md`.
