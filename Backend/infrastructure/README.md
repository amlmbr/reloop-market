# Backend/infrastructure/ : identité et observabilité

```
keycloak/realm/       reloop-realm.json : realm, clients (PKCE), rôles, comptes de démonstration, comptes de service (importé au démarrage)
keycloak/theme/       thème de connexion « reloop » (CSS, logo) monté en lecture seule dans le conteneur
Backend/observability/
  prometheus/         collecte des métriques et règles d'alerte
  grafana/            tableaux de bord et alertes PROVISIONNÉS (aucune configuration manuelle)
  otel/, tempo/       traces OpenTelemetry (collecteur -> Tempo)
  tools/              gen_dashboards.py : génère les tableaux de bord Grafana (JSON provisionnés)
```

Le fichier `docker-compose.yml` (à la racine) assemble tout : profils `core` (métier), `data` (temps réel), `observability`, `batch`.

## Vue d'ensemble
Identité (**Keycloak** : realm `reloop`, rôles, clients, thème, localisation FR/EN), certificats gRPC (TLS mutuel entre services), répartiteur de réplicas et déploiement Kubernetes.

