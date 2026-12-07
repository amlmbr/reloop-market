# Backlog et roadmap

Ordre imposé : 2 Backend/services/contrats/Keycloak → 3 interfaces → 4 Kafka/Spark/Lakehouse/observabilité → 5 réparations/traçabilité → 6 preuves et soutenance.

## Incrément 2 — reste à faire (le gros est fait et vérifié : voir progress.md)
1. ~~api-gateway~~ **fait** (voir progress.md). Reste : limitation d'appels distribuée (Redis) si plusieurs instances.
2. ~~insights-service~~ **fait** (incrément 4).
3. Catalogue : vérification « référence déjà commandée » (endpoint interne d'orders-service + jeton technique) pour autoriser la suppression d'un brouillon ; création de la ligne de stock à la création d'un produit.
4. ~~Relais de l'outbox vers Kafka~~ **fait** ; remboursement d'un paiement réussi dont la réservation est perdue ; test multi-instances du réconciliateur ; tests de charge.
5. HTTPS local pour Keycloak (connexion depuis téléphone/émulateur).

## Incrément 3 — interfaces (front-office web et back-office web FAITS ; reste ci-dessous)
Reste : essai du mobile natif (émulateur + HTTPS local), lecteur d'écran réel, mode sombre, création d'un client commercial depuis l'écran de commande, administration des utilisateurs (aujourd'hui : console Keycloak),
vérification de contraste des pages du back-office (seul le front-office a été regardé en détail), back-office sur petit écran (mise en page responsive écrite, non testée par capture).
Écrans sans traitement derrière : état « indisponible », jamais de données inventées.

## Incrément 4 — données temps réel et exploitation (FAIT : voir progress.md)
Reste (dettes de l'incrément 4) : Kafka multi-courtiers + TLS/SASL, Spark en cluster et test de charge, MinIO remplacé par une version maintenue (ADR-008), canal de notification des alertes Grafana,
traces du catalogue (Python), alerte `WAREHOUSE_SATURATION` dans le pipeline (capacité d'entrepôt absente des événements), seuil de stock bas par ligne (le pipeline utilise un seuil global configurable),
instrumentation de la qualité des données par table (taux de rejet par motif dans Grafana), recalage des fenêtres closes par le batch (aujourd'hui seulement comparé).

## Incrément 5 — extensions V1 (FAIT : voir progress.md)
Reste (dettes de l'incrément 5) : désignation d'un exemplaire par la vente en ligne (une commande ne désigne pas d'exemplaire : ADR-010), notification du client (e-mail/SMS) à l'arrivée d'une pièce,
photos et pièces jointes d'une demande, étiquette / code-barres des exemplaires, recherche approchante des modèles d'équipement (volontairement exclue), création de demande au nom d'un client par le personnel, nom de connexion affiché à la place de l'identifiant Keycloak.

## V2 (selon ressources) / V3 (roadmap documentée)
V2 : recommandation expliquée, priorisation des achats, assistant interne (RAG + outils, lecture seule ; message de configuration si aucun LLM n'est configuré).
V3 : extraction documentaire, prévision de demande, agent d'approvisionnement, fine-tuning ciblé.

## Incrément 6
Installation depuis zéro, CI (`.github/workflows/ci.yml`), preuves, guides utilisateur/technique, dossier de 15–25 pages (source structurée), plan de soutenance 20–30 min.

## Dettes connues
- `orders.total_cents` = Σ lignes vérifié par test seulement (pas de contrainte).
- Partition `DEFAULT` sur `stock_movements` : surveiller l'accumulation, créer les mois futurs.
- Durée de réservation (30 min) fixée dans le jeu de données : à rendre configurable dans stock-service.
- Aucun scan de secrets sur l'historique Git (pas de dépôt).
