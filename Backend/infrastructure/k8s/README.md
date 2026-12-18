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

Les deux clients gRPC en Python reçoivent `GRPC_DNS_RESOLVER=native` : mesuré ici, le résolveur propre à gRPC met 3 s à résoudre `stock-service`
(8 ms avec celui du système), plus que l'échéance de l'appel.

## Vue d'ensemble
**Pourquoi Kubernetes** : il tient le **registre de services** (chaque `Service` porte le même nom que sous Compose, donc aucun changement de code), relance les pods en échec, répartit le trafic et peut **multiplier les pods**. Le cluster `kind` local a 1 nœud de contrôle et 2 nœuds de travail ; chaque service applicatif y tourne en **2 réplicas**. **Le « scale out » est une responsabilité de Kubernetes** : à la main (`kubectl scale`) ou par un **HorizontalPodAutoscaler** (`hpa.yaml` : un autoscaler pour chacun des 10 services applicatifs, sur le **processeur** (65 % de la demande) et la **mémoire** (75 % de la limite), de 2 à 10 pods selon le service ; préparé, non appliqué ici).

## Utiliser

Prérequis : Docker Desktop, `kind`, `.env` et l'environnement `.venv`. Compose sert seulement à **construire** les images ; il peut rester arrêté.

```powershell
docker compose --profile core --profile data build
```

```powershell
.venv\Scripts\python.exe scripts\k8s.py up
```

Le script crée le cluster, démarre les bases, rejoue les migrations, démarre Keycloak, charge les données de démonstration, démarre le pipeline de
données puis les services. Prévoir plusieurs minutes et plusieurs gigaoctets (l'image Spark seule pèse 2,6 Go).

| Adresse (127.0.0.1) | Rôle |
|---|---|
| `http://127.0.0.1:18090` | passerelle du cluster |
| `http://localhost:18091` | Keycloak du cluster (mêmes comptes de démonstration que sous Compose) |
| `55433`, `57018` | PostgreSQL et MongoDB du cluster (chargement des données, diagnostic) |

```powershell
.venv\Scripts\python.exe -m pytest tests\k8s -v
```

```powershell
.venv\Scripts\python.exe scripts\k8s.py down
```

`down` supprime le cluster **et ses données**.

## Ce qui est dans le cluster, et ce qui n'y est pas

- **Dedans** : passerelle, validateur de jetons, auth, catalog, stock, orders, payment, repairs, assistant, insights (**2 Pods chacun**, sur deux
  nœuds de travail) ; Kafka, MinIO, relais outbox et Spark (**1 Pod chacun**, sur le plan de contrôle) ; PostgreSQL et MongoDB (volumes persistants), Keycloak, `grpc-certs` (sur le plan de contrôle) ; migrations Flyway et Alembic en `Job`.
- Les fichiers du dépôt (SQL, realm, thème, script des certificats) sont repris tels quels en `ConfigMap` : une seule définition avec Compose.
- **Pas dedans** : l'observabilité (Prometheus, Grafana, Tempo) et les applications web. Le traitement batch Spark de réconciliation n'est pas
  planifié dans le cluster.

## Particularités de fonctionnement

- Cluster **local** : trois nœuds qui sont trois conteneurs d'une même machine. Démonstration, pas une production ; aucun hébergement distant
  (aucun compte cloud, publication interdite).
- Bases, Keycloak, Kafka, MinIO, Spark et autorité des certificats restent en **un seul exemplaire**, sur le plan de contrôle : seul un nœud de travail peut être
  mis en maintenance sans coupure.
- La mise en maintenance est mesurée sur des lectures (état du catalogue et des commandes, liste des commandes), pas sur des écritures.
- Keycloak en mode développement (HTTP), bases sans réplica ni sauvegarde.
- Après le remplacement du Pod PostgreSQL, **quelques connexions à Keycloak sont refusées** (une par connexion de base morte dans son pool), puis tout
  reprend sans redémarrage. Les services Java et Python rouvrent les leurs sans erreur observée par les tests.
- Les certificats gRPC arrivent par des `Secret` : `grpc-certs` a le droit de lire et modifier ces trois `Secret` (`publish-certs.py`). Une
  **révocation** prend effet après leur mise à jour par le kubelet (62 s mesurées), pas immédiatement comme sous Compose. Pas de `cert-manager`.
- Pas de TLS hors gRPC, pas de `NetworkPolicy`, pas d'autoscaling.
- gRPC garde sa connexion ouverte : un client reste sur un des deux Pods `stock-service`, le `Service` ne répartit pas les appels un par un.
- Certains antivirus interceptent le TLS vers l'API du cluster (`x509: certificate signed by unknown authority`) : le script exécute donc
  `kubectl` dans le nœud. Pour utiliser `kubectl` depuis Windows, il faudrait une exception dans l'antivirus (non modifié ici).
