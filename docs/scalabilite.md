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

## Ce qui a été testé (18 décembre 2026, poste de développement, 15,5 Go alloués à Docker)
| Vérification | Fichier | Résultat |
|---|---|---|
| Chaque service tourne en double et les deux instances servent des demandes ; une instance qui démarre ne touche pas aux tâches d'une instance vivante | `tests/replicas/test_two_instances.py` (`REPLICAS=2`) | **vérifié** : 2 réussis |
| **Black Friday** : 60 commandes simultanées pour 12 pièces, pas de survente, aucune 5xx finale, toutes les commandes terminées, plusieurs instances utilisées | `tests/replicas/test_black_friday.py` | **vérifié** avec 2 instances de chaque service (réussi) puis avec **3 instances de commandes, stock, paiement et catalogue** (3 passages consécutifs réussis : 12 payées, 48 refusées, 3 instances utilisées, environ 5 s, 0 réponse 503 observée ; 3 rafales sur 6 avaient reçu des 503 avant que le test sache rejouer, voir ci-dessous) |
| Envois simultanés derrière le répartiteur | `tests/integration/*/test_burst_*.py` | **non rejoué** dans cette configuration |

### Ce que les essais ont montré (à lire avant une démonstration)
1. **Une commande traverse le catalogue, le stock puis le paiement : mettre à l'échelle la chaîne entière**, pas seulement `orders-service`. Sous la rafale, `orders-service` a parfois reçu un dépassement de délai du catalogue (2 s de lecture) et répondu **503 « catalogue indisponible »** : c'est le comportement prévu (le client rejoue avec la même `Idempotency-Key`, aucune commande n'est créée à moitié). Mesure : sur 6 rafales avant que le test sache rejouer, 3 ont reçu au moins une 503 (1 sur 1 avec un seul catalogue ; 2 sur 5 avec 3 instances du catalogue). **La cause (délai du catalogue sous charge sur un poste partagé) n'est pas supprimée, seulement bornée** ; sur 3 rafales suivantes avec le test qui rejoue, 0 réponse 503 a été observée. Le test rejoue désormais les 503 comme un client qui suit le contrat, les compte et les affiche ; il refuse toujours une 5xx finale et toute survente.
2. **La limite de connexions PostgreSQL est la première à tomber.** Avec 4 instances de chaque service Java, la limite par défaut (100 connexions) était atteinte avant le démarrage de la dernière instance (`remaining connection slots are reserved`, la migration de l'analytique échouait). La base démarre maintenant avec `max_connections=400` (`docker-compose.yml`). Règle : instances × 10 connexions par service Java < `max_connections`.
3. **La mémoire du poste est la limite suivante.** 4 instances de chacun des 9 services (36 conteneurs applicatifs en plus du reste) ont saturé la machine virtuelle de Docker : le moteur Docker a répondu 500 pendant plusieurs minutes et Keycloak a été tué par manque de mémoire (code 137). Rien n'est perdu (les volumes sont intacts), mais **ne pas monter ce profil sur un portable**. Configuration recommandée pour une démonstration : toutes les instances à 2 (`REPLICAS=2`), ou 1 partout et 3 sur la chaîne d'une commande :
```powershell
$env:REPLICAS = 1
docker compose -f docker-compose.yml -f docker-compose.replicas.yml --profile core --profile data up -d --wait --scale orders-service=3 --scale stock-service=3 --scale payment-service=3 --scale catalog-service=3
```
4. Retour à une instance : voir plus haut (suppression du répartiteur, arrêt et suppression des instances `-2` et suivantes, `up -d --wait`).

## Limites et points d'attention
1. **PostgreSQL est le goulot** : chaque instance ouvre son propre lot de connexions. N instances × taille du pool doivent rester sous `max_connections` ; au-delà, mettre un répartiteur de connexions (PgBouncer) et des réplicas en lecture. Non mesuré ici.
2. **Kafka à un seul broker** et **MinIO sur un seul serveur** ne sont pas hautement disponibles : voir `docs/lac-durabilite.md`.
3. **Le paiement** est simulé (ou Stripe en mode test) : sa capacité réelle n'est pas celle d'un fournisseur de production.
4. La limite de débit de la passerelle (par utilisateur et par adresse IP) protège les services d'un pic : un pic légitime très fort demande de relever ces limites en même temps que le nombre d'instances.
5. Les tâches planifiées de chaque service (réconciliation des sagas, envoi des e-mails) tournent sur **chaque** instance : elles sont conçues pour se partager le travail sans doublon ; la preuve est le test ci-dessus et les tests d'envois simultanés.
6. Un test de charge sur ce poste mesure l'ordre de grandeur, pas la capacité d'une plateforme réelle.
