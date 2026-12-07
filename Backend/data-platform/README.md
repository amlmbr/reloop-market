# Backend/data-platform/ : temps réel et lac de données

```
outbox-relay/    lit les tables `outbox_events` des services et publie dans Kafka (au moins une fois) ; reprise après arrêt brutal
streaming/       Spark Structured Streaming : pipeline.py (Kafka -> raw/staging/curated Delta sur MinIO -> PostgreSQL analytics),
                 batch.py (rapprochement), warmup.py (préchauffage)
minio/           stockage objet : image épinglée, création des 4 zones et des politiques
event-generator/ générateur d'événements de charge (démonstration de panne et de reprise)
catalog/         gen_catalog.py : catalogue de données (source, responsable, mise à jour) généré depuis les tables Delta
```

Zones : raw (brut) -> staging (normalisé, qualité, quarantaine) -> curated (propre, Delta) -> consumption (agrégats). Garantie : au moins une fois + écritures idempotentes = effet exactement une fois.
Détail : `docs/architecture/data-platform.md`, runbook `docs/runbooks/data-platform.md`.
