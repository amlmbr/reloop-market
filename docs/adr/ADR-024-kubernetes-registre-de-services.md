# ADR-024 — Kubernetes comme registre de services

Date : 2026-12-07 · Statut : accepté et appliqué (cluster local de démonstration)

## Contexte
Le cours distingue registre et découverte de services. Sous Compose, la découverte repose sur le DNS de Docker : il n'y a pas de registre piloté
par la santé des instances.

## Décision
Déployer les services applicatifs dans Kubernetes (`kind`, cluster `reloop`) : `Service` + `EndpointSlice` forment le registre, les sondes
décident qui y est inscrit, le DNS du cluster assure la découverte côté serveur. Pas de Consul ni d'Eureka : Kubernetes fournit déjà ces rôles.

Les noms restent ceux de Compose, donc le code ne change pas. Bases et Keycloak restent sous Compose, inscrits par des `Service` sans sélecteur.
Compose reste le mode de développement et de test.

## Conséquences et limites
Voir [Backend/infrastructure/k8s/README.md](../../Backend/infrastructure/k8s/README.md). Preuve : `docs/evidence/kubernetes-20261207.txt`.
