# Scalabilité : plusieurs instances d'un service (Black Friday)

Quand beaucoup de clients commandent en même temps, on **multiplie les instances** du service concerné (mise à l'échelle horizontale) au lieu de grossir une seule machine. Ce document dit ce qui est prévu, comment le faire, ce qui a été testé et les limites.

## Principe
- Les services métier sont **sans état local** : tout l'état est en base (PostgreSQL, MongoDB) ou dans Kafka. N'importe quelle instance peut répondre à n'importe quelle demande.
- Les écritures sont protégées **dans la base**, pas dans la mémoire d'une instance : réservations de stock (mises à jour conditionnelles), clés d'idempotence, une seule saga par commande, file des e-mails clients (`FOR UPDATE SKIP LOCKED` : deux instances ne prennent jamais le même e-mail).
- La passerelle (NGINX) et le répartiteur résolvent le nom du service **à chaque demande** par le DNS de Docker (ou de Kubernetes) : une instance ajoutée reçoit du trafic en quelques secondes, une instance retirée n'en reçoit plus.

## Docker Compose (poste de démonstration)
Fichier : `docker-compose.replicas.yml` (surcouche de `docker-compose.yml`). Il lance **plusieurs instances de chaque service qui reçoit des demandes** (`orders`, `stock`, `payment`, `catalog`, `auth`, `gateway-auth`, `repairs`, `assistant`, `insights`) derrière un répartiteur qui reprend les ports habituels.

```powershell
# 2 instances (défaut)
docker compose -f docker-compose.yml -f docker-compose.replicas.yml --profile core --profile data up -d --wait
# 4 instances de chaque service (Black Friday)
$env:REPLICAS = 4
docker compose -f docker-compose.yml -f docker-compose.replicas.yml --profile core --profile data up -d --wait
# changer le nombre d'instances d'un seul service, sans toucher aux autres
docker compose -f docker-compose.yml -f docker-compose.replicas.yml --profile core --profile data up -d --no-deps --scale orders-service=6 orders-service
# vérifier la répartition, puis la tenue à la charge
python -m pytest tests/replicas -v
# revenir à une instance
docker compose -f docker-compose.yml -f docker-compose.replicas.yml --profile core --profile data rm -sf replica-balancer
docker compose --profile core --profile data up -d --wait
```
Restent en **un seul exemplaire** : bases, Keycloak, gateway NGINX, relais d'événements (`outbox-relay`), flux Spark et Flink. Ce sont des traitements continus ou des composants d'état : on les met à l'échelle autrement (partitions Kafka, paramètres Spark/Flink, réplication des bases).

## Kubernetes (cible de production)
Les manifestes de `Backend/infrastructure/k8s/` déclarent déjà **2 réplicas** par service. `Backend/infrastructure/k8s/hpa.yaml` ajoute un **HorizontalPodAutoscaler** par service chaud (`orders`, `stock`, `payment`, `catalog`, `api-gateway`) : de 2 à 10 pods selon la charge CPU. Statut : **préparé, non exécuté** (aucun cluster n'a appliqué ce fichier ici ; les 2 réplicas fixes ont été vérifiés sur un cluster local de trois nœuds le 2026-12-08).

## Ce qui a été testé
| Vérification | Fichier | Statut |
|---|---|---|
| Chaque service tourne en double et les deux instances servent des demandes | `tests/replicas/test_two_instances.py` | exécuté (voir le rapport final) |
| Envois simultanés sur les services Java et Python avec plusieurs instances | `tests/integration/*/test_burst_*.py` lancés derrière le répartiteur | exécuté (voir le rapport final) |
| **Black Friday** : 60 commandes simultanées pour 12 pièces, pas de survente, aucune erreur 5xx, toutes les commandes terminées, plusieurs instances utilisées | `tests/replicas/test_black_friday.py` | voir le rapport final |

## Limites et points d'attention
1. **PostgreSQL est le goulot** : chaque instance ouvre son propre lot de connexions. N instances × taille du pool doivent rester sous `max_connections` ; au-delà, mettre un répartiteur de connexions (PgBouncer) et des réplicas en lecture. Non mesuré ici.
2. **Kafka à un seul broker** et **MinIO sur un seul serveur** ne sont pas hautement disponibles : voir `docs/lac-durabilite.md`.
3. **Le paiement** est simulé (ou Stripe en mode test) : sa capacité réelle n'est pas celle d'un fournisseur de production.
4. La limite de débit de la passerelle (par utilisateur et par adresse IP) protège les services d'un pic : un pic légitime très fort demande de relever ces limites en même temps que le nombre d'instances.
5. Les tâches planifiées de chaque service (réconciliation des sagas, envoi des e-mails) tournent sur **chaque** instance : elles sont conçues pour se partager le travail sans doublon ; la preuve est le test ci-dessus et les tests d'envois simultanés.
6. Un test de charge sur ce poste mesure l'ordre de grandeur, pas la capacité d'une plateforme réelle.
