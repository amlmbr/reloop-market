# Scénarios de démonstration : quoi faire, avec quel rôle

Identifiants à copier-coller : `IDENTIFIANTS-DEMO.local.md` (aucun mot de passe ici). Lancement, adresses et outils : [guide-demo.md](guide-demo.md). Avant de commencer : Docker Desktop démarré, `python scripts/health_check.py` tout `OK`, modèle de l'assistant réchauffé (voir fin de page).

## Avant la démonstration : données simulées et livraison en direct
```powershell
.venv\Scripts\python scripts\demo_historique.py              # historique simulé de 5 semaines : courbes des commandes et du chiffre d'affaires avec hausses et baisses (une seule fois)
.venv\Scripts\python scripts\demo_donnees.py donnees              # commandes à plusieurs états, livraisons terminées, réparations de 5 secteurs avec un réparateur à chaque étape
.venv\Scripts\python scripts\demo_donnees.py livraison --minutes 8  # une commande en cours : le livreur se déplace en temps réel pendant 8 minutes (à lancer 1 minute avant de montrer la carte)
```
Le script affiche le numéro de commande et l'adresse du suivi : **client** `customer.a` → http://localhost:8081/order/<numéro> (carte « Suivi en direct », badge « position simulée ») ; **livreur** `courier.a` → http://localhost:8082/courier ; **logistique** → Livraisons. Les données sont simulées par l'API (vraies règles métier, paiement simulé).

## Où est l'interface de suivi du livreur en temps réel ?
- **Client** : boutique → **Mes commandes** → ouvrir la commande en cours de livraison → bloc **« Suivi en direct »** avec la carte, le point du livreur qui bouge et l'état (à partir de la prise en charge).
- **Livreur** : back-office → **Mes livraisons** (`/courier`) : prendre en charge, partager sa position (téléphone) ou **trajet de démonstration** (position simulée).
- **Logistique / administration** : back-office → **Livraisons** : en haut, le tableau **« Livraisons en direct »** (livreurs en route, distance restante, âge de la dernière position, carte au choix, indicateurs), puis l'état de chaque livraison, l'affectation, les incidents.

## Où poser une question à l'assistant ?
Bouton rond/vert **« Assistant »** en bas à droite de **toutes** les pages : boutique (visible aussi pour un visiteur, qui est invité à se connecter) et back-office (ouvre la page Assistant). On tape la question puis « Envoyer » ; la réponse s'affiche dans la conversation. En haut du panneau : **Nouvelle conversation**, **Historique** (les conversations des 30 derniers jours : un clic les rouvre) et **Nouvelle fenêtre** (ouvre l'assistant dans une autre fenêtre pour poser deux questions en parallèle).

## Scénario 1 : le client commande, suit sa livraison et voit le livreur bouger (≈ 8 min)
Rôles : **client `customer.a`** (boutique http://localhost:8081), **logistique `logistics.demo`** et **livreur `courier.a`** (back-office http://localhost:8082).
1. **Client** : catalogue (sans connexion : consultable), changer la langue FR/EN en haut, ouvrir une fiche, « Se connecter », ajouter au panier, commander (paiement simulé, aucune vraie carte).
2. **Mailpit** (http://127.0.0.1:18025) : l'e-mail « commande confirmée » est arrivé.
3. **Logistique** : Livraisons → la livraison de la commande → affecter le livreur suggéré (`courier.a`).
4. **Livreur** (`/courier`) : « Prendre en charge » → l'e-mail « colis récupéré » arrive dans Mailpit ; lancer le **trajet de démonstration** (position simulée) ou partager la position du téléphone.
5. **Client** : Mes commandes → la commande → **suivi avec la carte** : le point du livreur se déplace en temps réel ; la livraison passe à « Livrée » quand le livreur la termine.

## Scénario 2 : acheter un moteur et se faire proposer une réparation (≈ 6 min)
Rôles : **client**, puis **commercial `sales.demo`**.
1. **Client** : catalogue → secteur « Aéronautique civile » (ou « Ferroviaire ») → catégorie « Moteurs » → fiche d'un moteur : le bloc **« Faire réparer ou entretenir »** montre les réparateurs partenaires disponibles pour ce domaine. Plus bas : recommandations (« souvent acheté avec »).
2. **Client** : « Demander une réparation » : la demande s'ouvre préremplie (secteur, catégorie) ; choisir le modèle, décrire la panne, envoyer. Les pièces disponibles sont proposées (rien n'est réservé sans votre accord).
3. **Commercial** : Réparations → la demande → bloc **« Réparateur partenaire »** : suggestions classées par domaine, disponibilité et charge, avec les raisons ; les réparateurs écartés disent pourquoi. « Contacter ce réparateur » (message facultatif) → **e-mail au réparateur dans Mailpit**.
4. **Commercial** : « Le réparateur accepte » → « Intervention commencée » → « Intervention terminée ».
5. **Client** : Mes réparations → la demande : carte « Réparateur partenaire » avec l'avancement ; **les coordonnées du réparateur n'apparaissent qu'après l'acceptation**.
6. **Commercial** : Réparateurs (menu) : annuaire par secteur, disponibilité, charge ; en ajouter un, le passer « Indisponible » (il disparaît alors des suggestions).

## Scénario 3 : l'assistant (≈ 5 min)
Rôles : **client** (bulle d'assistant de la boutique) et **administrateur `admin.demo`** (menu « Assistant »). Questions prêtes à coller : [questions-assistant-demo.md](questions-assistant-demo.md). L'assistant tourne sur un modèle **local** (Ollama) : compter 5 à 40 secondes par réponse.

## Scénario 4 : pilotage, rapports et alertes (≈ 8 min)
Rôles : **analyste `analyst.demo`**, **administrateur**, **logistique**.
1. **Analyste** : Vue d'ensemble (période 24 h / 7 j / 30 j), Rapports → « Chiffre d'affaires hebdomadaire » (exports PDF, XLSX, CSV) puis « mensuel ».
2. **Administrateur** : relancer un rapport hebdomadaire ; **Airflow** (http://127.0.0.1:18085) : le DAG `reloop_weekly_revenue_report` ; **Mailpit** : e-mail du rapport.
3. **Logistique** : Alertes : alertes de stock (filtrer par type ou gravité : plusieurs milliers sont des alertes de produits de test), prendre en charge / acquitter une alerte.
4. **Observabilité** : Grafana http://localhost:13000 → tableaux « Santé des services », « Ressources consommées », « Communications entre services et assistant », « Flux de données » ; Flink http://127.0.0.1:18082 (alertes de stock en continu) ; Prometheus http://localhost:19090/targets.
5. **Panne en direct (facultatif, 2 min)** : `docker stop reloop-market-payment-service-1` → Grafana : « Service hors service » passe en alerte et un e-mail technique arrive dans Mailpit (`plateforme@reloop.example`) ; relancer : `docker start reloop-market-payment-service-1`. **Toutes les pannes possibles (Spark, Airflow, Flink, Kafka, MinIO, Keycloak…), ce qu'on voit et comment réparer : [pannes-demo.md](pannes-demo.md).**

## Scénario 5 : droits par rôle (≈ 3 min)
Se connecter successivement avec `catalog.demo` (produits et photos seulement), `logistics.demo` (stock, livraisons), `sales.demo` (commandes, réparations, réparateurs), `analyst.demo` (lecture) : les menus changent et un accès direct à une page interdite affiche un refus. Keycloak (http://localhost:18080/admin, royaume `reloop`) montre les comptes et les rôles.

## Avant de démarrer : réchauffer l'assistant
```powershell
ollama run llama3.2 "ok" --keepalive 30m
```
Le service garde ensuite le modèle chargé 30 minutes entre deux questions. Si une réponse dépasse 60 s : reposer la question une fois.

## Limites à connaître
- Paiement **simulé** (aucun tableau de bord Stripe) ; e-mails dans **Mailpit**, pas dans une vraie boîte.
- Les réparateurs sont des entreprises **fictives** de démonstration, sans certification ni agrément inventés.
- L'assistant local se trompe parfois (voir la liste de questions fiables) : ne pas improviser de questions hors liste pendant une démonstration devant un public.
