# État restaurable de la version validée (2026-11-24, avant la phase « assistants, automatisations, routeur »)

Pas de dépôt Git : la version est restaurable par **archive + sauvegardes + images étiquetées**.

| Élément | Où | Empreinte / identifiant |
|---|---|---|
| Sources (hors `node_modules`, `.venv`, `dist`, `backups`) **avec `.env` (secrets locaux : ne jamais publier)** | `C:\efrei\Data use case\reloop-market-VALIDE-20261124.zip` (73,7 Mo, 1 310 fichiers) | sha256 `339635fd8c2c0f4f9c8768aacb300102000f780d5e57fc525d915cf4385aaf25` |
| PostgreSQL + MongoDB (sauvegarde restaurée et comparée) | `backups/<horodatage>/` ; compte rendu `docs/evidence/backup-restore-20261124T153151Z.md` | restauration réussie, empreintes identiques |
| Lac (volume MinIO `miniodata`, écrivains arrêtés pendant la copie) | `backups/lac-20261124/miniodata.tgz` (529 Mo) | sha256 `03cf8cdc5be3269d61dab545006eb9f5f011b06e2007a2660e49bedbe34fc840` |
| Images Docker | étiquette `:validated-20261124` sur chaque image `reloop-*` | `00-images-validees.txt` |
| État de test de référence | intégration 575/575, e2e 168/168, données 39/39, recette 231/231 | `docs/evidence/validation-20261123/` |

## Restaurer
1. Décompresser l'archive à côté du dossier (ou à la place) ; conserver `.env` (la clé `PSEUDO_KEY` doit correspondre aux codes du lac).
2. Images : `docker tag reloop-<service>:validated-20261124 reloop-<service>:dev` pour chaque service (ou reconstruire : `docker compose --profile core --profile data --profile observability build`).
3. Bases : voir `scripts/backup_restore_check.py` (la restauration est éprouvée dans des cibles isolées) ; pour remplacer les volumes de travail, arrêter la pile, restaurer les dumps dans PostgreSQL/MongoDB.
4. Lac : arrêter `spark-streaming` et `minio`, `docker run --rm -v reloop-market_miniodata:/d -v <dossier>:/b alpine sh -c "cd /d && tar xzf /b/miniodata.tgz"`, redémarrer. Sinon : `python scripts/reset_data_platform.py --yes` reconstruit le lac depuis l'outbox.
**Limite** : la restauration complète des volumes de travail n'a pas été rejouée (seule la restauration en cibles isolées l'est, par prudence).
