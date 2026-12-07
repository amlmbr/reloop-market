# Kubernetes : le registre de services

Sous Compose, un nom comme `stock-service` est résolu par le DNS de Docker. Ici, c'est **Kubernetes** qui tient le registre :

| Notion du cours | Dans ce dossier |
|---|---|
| Inscription d'une instance | automatique : le `Service` sélectionne les Pods `app: <nom>` et tient la liste de leurs adresses (`EndpointSlice`) |
| Contrôle de santé | `readinessProbe` : seul un Pod prêt est inscrit ; `livenessProbe` : un Pod bloqué est redémarré |
| Découverte | DNS du cluster (`kube-dns`) : le client appelle `http://stock-service:8002`, sans connaître d'adresse |
| Désinscription | un Pod arrêté sort de la liste ; son remplaçant y entre |
| Répartition de charge | côté serveur, par le `Service` (découverte « server-side ») |

Les noms sont ceux de Compose : **aucun code de service ne change**. Seule la passerelle NGINX a deux réglages (`RELOOP_DNS_RESOLVER`,
`RELOOP_AUTH_UPSTREAM`) et reçoit une table de routage avec les noms complets, car son résolveur n'applique pas les domaines de recherche.

## Utiliser

Prérequis : Docker Desktop, `kind`, et la pile Compose démarrée (bases et Keycloak).

```powershell
docker compose --profile core up -d --build
```

```powershell
.venv\Scripts\python.exe scripts\k8s.py up
```

La passerelle du cluster répond sur `http://127.0.0.1:18090`.

```powershell
.venv\Scripts\python.exe -m pytest tests\k8s -v
```

```powershell
.venv\Scripts\python.exe scripts\k8s.py down
```

## Ce qui est dans le cluster, et ce qui n'y est pas

- **Dedans** : passerelle, validateur de jetons (2 Pods), auth-service (2 Pods), catalog (2 Pods), stock, orders, payment, repairs, assistant.
- Les certificats gRPC générés par Compose sont copiés dans le cluster (`Secret` `grpc-server-tls` pour stock, `ConfigMap` `grpc-ca` pour les clients).
- **Dehors (Compose)** : PostgreSQL, MongoDB, Keycloak, inscrits au registre par des `Service` sans sélecteur ; insights, Kafka, Spark,
  MinIO et l'observabilité ne sont pas déployés dans le cluster (leurs routes répondent 502 par la passerelle du cluster).

## Limites

- Cluster local à un seul nœud : démonstration, pas une production (TLS interne pour le gRPC seulement, pas de `NetworkPolicy`, pas d'autoscaling).
- gRPC garde sa connexion ouverte : avec plusieurs Pods `stock-service`, un `Service` simple ne répartirait pas les appels un par un.
- Le cluster et Compose partagent la même base : supprimer le cluster (`down`) après la démonstration.
- Certains antivirus interceptent le TLS vers l'API du cluster (`x509: certificate signed by unknown authority`) : le script exécute donc
  `kubectl` dans le nœud. Pour utiliser `kubectl` depuis Windows, il faudrait une exception dans l'antivirus (non modifié ici).
