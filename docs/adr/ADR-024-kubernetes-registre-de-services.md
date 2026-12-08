# ADR-024 — Kubernetes comme registre de services

Date : 2026-12-07, complété le 2026-12-08 · Statut : accepté et appliqué (cluster local de démonstration)

## Contexte
Le cours distingue registre et découverte de services. Sous Compose, la découverte repose sur le DNS de Docker : il n'y a pas de registre piloté
par la santé des instances.

## Décision
Déployer dans Kubernetes (`kind`, cluster `reloop`) : `Service` + `EndpointSlice` forment le registre, les sondes décident qui y est inscrit, le
DNS du cluster assure la découverte côté serveur. Pas de Consul ni d'Eureka : Kubernetes fournit déjà ces rôles.

Les noms restent ceux de Compose, donc le code ne change pas. PostgreSQL, MongoDB, Keycloak et les certificats gRPC sont **dans le cluster**
(volumes persistants, migrations en `Job`) ; le cluster ne dépend plus de la pile Compose. Compose reste le mode de développement et de test.

## Plusieurs nœuds (2026-12-08)
- Un plan de contrôle et **deux nœuds de travail** ; chaque service a **deux copies**, réparties sur les deux nœuds, avec un
  `PodDisruptionBudget` (au moins une copie pendant une maintenance).
- Les certificats gRPC passent par trois `Secret` au lieu d'un dossier du nœud. `grpc-certs` reçoit un **droit nouveau** dans le cluster : lire et
  modifier ces trois `Secret`, et rien d'autre ; la clé de l'autorité n'y est pas publiée.
- `preStop` de 5 s : sans lui, la mise en maintenance d'un nœud donnait des réponses 503 (copie arrêtée avant d'être oubliée par les autres nœuds).

## Pipeline de données dans le cluster (2026-12-08)
`insights-service` (deux copies), Kafka, MinIO, le relais outbox et Spark sont déployés dans le cluster, avec les mêmes images, fichiers et
variables que sous Compose. Kafka, MinIO et les deux traitements sont en **un seul exemplaire** sur le plan de contrôle : les faire entrer dans le
cluster ne les rend pas hautement disponibles. L'observabilité et les applications web restent hors du cluster.

## Conséquences et limites
Voir [Backend/infrastructure/k8s/README.md](../../Backend/infrastructure/k8s/README.md). Preuve :
`docs/evidence/kubernetes-20261208-pipeline.txt` (15 tests avec le pipeline ; auparavant 13 sans lui).
