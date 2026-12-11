# ReLoop Market — fonctionnalités, services et interfaces (guide détaillé)

Ce guide décrit, en langage simple, **tout ce que fait la plateforme** : ce que voit le client (front-office), ce que voit le personnel (back-office), les services qui travaillent derrière, la plateforme de données et la supervision. Les statuts suivent la règle du projet : *vérifié* (un test ou une commande a tourné), *partiel*, *non vérifié*, *bloqué*. Les chiffres de tests sont dans `docs/progress.md` et `docs/evidence/`.

## 1. Vue d'ensemble

ReLoop Market est une place de marché de **pièces de réemploi** pour trois secteurs : l'automobile, l'aéronautique civile et la maintenance industrielle. Un client trouve une pièce, vérifie sa disponibilité réelle et sa compatibilité documentée, commande, paie, suit la livraison, et peut demander une réparation. Le personnel gère le catalogue, les stocks, les commandes, les réceptions, les réparations, les achats, et surveille la santé de la plateforme. Tout passe par une **passerelle unique** (NGINX) qui vérifie l'identité (Keycloak, jeton JWT) avant d'atteindre un service ; chaque service possède ses propres données et n'écrit jamais dans celles d'un autre.

Le même code React Native (Expo) produit les applications **web, Android et iOS** ; la boutique (`Frontend/apps/customer`) et le back-office (`Frontend/apps/admin`) partagent un kit visuel (`Frontend/packages/ui`), un client d'API (`api-client`), des types générés depuis le contrat OpenAPI (`shared-types`) et la gestion de connexion (`auth`).

## 2. Front-office (boutique client)

**Accueil.** Une page d'ouverture avec un grand titre, une recherche, une photographie réelle légendée (elle précise toujours si c'est la pièce, le modèle ou une simple illustration de famille), le nombre réel de références par secteur (lu dans le catalogue), un film de présentation de 30 secondes avec voix française (affiche légère, le film ne se charge qu'au clic, transcription toujours affichée), et des engagements de confiance (« rien sans votre accord »). Les effets (dégradé jade-ambre, verre strié, trame technique) sont décoratifs et ignorés des lecteurs d'écran.

**Catalogue et fiche produit.** Grille adaptative avec recherche, filtres (catégorie, secteur, état, disponibilité), tri et pagination exécutés par l'API. La fiche présente la galerie de photos (zoom au clavier), le prix, la disponibilité lue auprès du stock, les caractéristiques, les compatibilités *validées* (jamais inventées), les références compatibles et l'ajout au panier ou aux favoris. Une photo absente s'affiche comme « Photo indisponible » : jamais l'image d'une autre référence.

**Panier, commande et paiement.** Le panier signale les produits devenus indisponibles, les prix modifiés et les stocks insuffisants ; il ne réserve rien. À la confirmation, la commande part avec une **clé d'idempotence** (rejouée si la réponse se perd : jamais deux commandes). Le serveur recalcule le total. Le paiement est **simulé** par défaut ; en mode **Stripe test**, le client est envoyé sur la page de paiement hébergée de Stripe (cartes de test uniquement, aucun argent réel, aucune donnée de carte chez ReLoop), puis revient sur l'application par adresse de retour (web) ou lien profond (mobile) et la commande est vérifiée.

**Suivi de commande.** Statut réel, chronologie, articles, explication métier d'un échec (stock insuffisant, paiement refusé, vérification en cours), ticket de livraison (LIV-AAAAMMJJ-xxxxxx), transporteur simulé, et **annulation** tant que le livreur n'a pas pris le colis (remboursement et remise en stock).

**Réparations.** Un parcours en trois étapes (équipement, pièces, détails) crée une demande ; la plateforme propose des pièces avec une **explication** du rapprochement, que le client accepte ou refuse. Un rail « Pour votre atelier » recommande des pièces.

**Compte, favoris, aide, assistant.** Profil (session, déconnexion), favoris relus à l'API (prix et disponibilité actuels), aide courte. L'**assistant** (bouton rond avec icône sur téléphone ; icône + libellé sur tablette et bureau) répond à partir du catalogue public et **de vos propres commandes et dossiers**, cite ses sources avec l'heure de lecture, propose des pages à ouvrir que le client confirme d'un clic, et ne commande, ne paie ni ne réserve rien.

**Adaptation aux écrans.** Téléphone : barre d'onglets en bas ; tablette : rail d'icônes à gauche ; bureau : menu latéral réductible. Thème clair/sombre, réduction des mouvements, focus clavier, cibles tactiles d'au moins 44 px.

## 3. Back-office (personnel)

Réservé aux rôles internes (`admin`, `analyst`, `catalog_manager`, `logistics`, `sales`) ; un client n'y entre pas, et chaque service revérifie les droits.

**Tableau de bord** : accès rapide aux modules selon le rôle. **Catalogue** : gestion des références (recherche, filtres, tri et pagination côté API GraphQL, création, modification avec versions optimistes, archivage, disponibilité lue chez Stock). **Commandes** : liste paginée, détail, historique et transitions de statut autorisées selon le rôle ; création pour un client. **Logistique** : entrepôts et taux de remplissage, stocks, réception, mouvements, exemplaires traçables (numéro, provenance, état). **Réceptions** : un document fournisseur est extrait, validé (raison précise de chaque attente) puis exécuté par une personne ; un document rejoué ne double jamais un stock. **Réparations** : demandes, propositions expliquées, décision pour le compte du client, clôture. **Approvisionnements** : plan d'achats sous budget et prévision de la demande ; brouillons d'achat préparés par l'assistant, **approuvables** par une personne (fournisseurs simulés). **Assistant interne** : agit avec les droits de l'utilisateur, affiche l'état réel de ses moteurs (Llama local vérifié ; Azure/Foundry jamais exécuté, donc « non configuré »). **Rapports** : journalier, hebdomadaire ou à la demande, chiffres calculés par le serveur, sections indisponibles signalées avec leur cause (jamais « 0 » trompeur), fichiers téléchargeables après relecture. **Supervision** : santé de chaque service, circuits, sagas ouvertes, état du pipeline de données, liens vers Grafana. **Paramètres** : session, rôles, déconnexion.

**Alertes** (`/alerts`) : centre d'alertes (ADR-033). La **condition** (active ou résolue) est décidée par le moteur de la règle ; le **traitement** (acquitter, affecter, commenter, différer) est décidé par l'équipe et tracé. Les droits dépendent du rôle ET du type d'alerte (logistique : stock et entrepôts ; administration : tout, avec dérogation motivée ; analyse : lecture seule). Une alerte écartée alors que sa condition est active reste visible. Abonnements d'équipe aux e-mails (administration).

**Livraisons** (`/deliveries`) et **Mes livraisons** (`/courier`, rôle livreur) : états de livraison, affectation suggérée, espace du livreur qui n'agit que sur SES missions (ADR-031).

**Rapports** (`/reports`) : deux onglets. *Rapports de l'assistant* (à la demande, personnels) et *Chiffre d'affaires hebdomadaire* (ADR-035) : rapport officiel de la semaine civile Europe/Paris, calculé par un job Spark orchestré par Airflow, avec révisions numérotées, comparaison à la semaine précédente, qualité des données, pilotage, exports PDF/XLSX/CSV et relance d'une semaine terminée (administration). Les paiements étant simulés ou en mode test, l'écran le dit.

## 4. Services

- **api-gateway (NGINX)** : point d'entrée unique ; valide l'identité via `gateway-auth-service`, limite le débit par utilisateur et par adresse, gère CORS et en-têtes, route vers les services. Un échec d'identité n'est jamais accepté par défaut.
- **gateway-auth-service / auth-service (Python)** : validateur de jeton pour la passerelle ; façade de connexion devant **Keycloak** (OIDC, PKCE, jetons courts de 15 min, rôles dans le jeton).
- **orders-service (Java)** : commandes et **saga** (réserver le stock, payer, compenser en cas d'échec), états intermédiaires (paiement en vérification, compensation), annulation, ticket de livraison, idempotence, relecture de réconciliation, journal d'événements (outbox).
- **stock-service (Java)** : stocks, entrepôts, **réservations atomiques**, exemplaires traçables, réceptions.
- **payment-service (Java)** : paiements et remboursements ; fournisseur *simulé* (défaut) ou *Stripe test* (session hébergée, relecture, remboursement, webhook signé) ; tentatives et nouvelle tentative explicite.
- **catalog-service (Python, MongoDB)** : catalogue, API REST et GraphQL, photos et provenance.
- **repairs-service (Python)** : demandes de réparation, rapprochement expliqué, recommandations, plan d'achats, prévision.
- **assistant-service (Python, Ollama)** : assistant à outils, sources et droits, recherche documentaire, secours Llama local, brouillons d'achat.
- **insights-service (Python)** : indicateurs, incidents d'alerte et leur traitement, abonnements, rapports hebdomadaires du chiffre d'affaires, alimentés par la plateforme de données. **notification-worker** : vide la file des e-mails d'alerte (reprises bornées, états explicites) ; **Mailpit** : serveur SMTP de capture (rien ne quitte la plateforme).
- **reloop-common (Java)** : erreurs normalisées, corrélation, sécurité JWT, idempotence, outbox.

## 5. Données et temps réel

Le **outbox-relay** lit les journaux d'événements des services et les publie dans **Kafka** (au moins une fois, reprise après arrêt brutal). **Spark Structured Streaming** les traite en zones raw → staging (qualité, quarantaine) → curated (Delta sur **MinIO**) → agrégats dans PostgreSQL (`analytics`) ; **Spark batch** rapproche et corrige. Avec des écritures idempotentes, l'effet est « exactement une fois ». **Airflow** orchestre des contrôles (contrat d'événements, état du pipeline, vérifications ReLoop). Un **générateur d'événements** simule une charge pour démontrer panne et reprise. Les données personnelles sont pseudonymisées dans le pipeline.

**Architecture Lambda** (ADR-034, amendée le 2026-12-11). Le *batch* joue trois rôles distincts : **bootstrap historique** (un instantané des niveaux de stock avec des offsets de coupure, pour qu'un moteur rapide démarre juste : Kafka ne garde que 7 jours), **recalcul batch** (commandes par jour, rapport hebdomadaire et ses révisions : le batch fait foi) et **consolidation des vues provisoires** (la vue de stock écrite par le flux est confrontée au recalcul complet, les écarts sont chiffrés et corrigés). Chaque règle d'alerte a un **propriétaire explicite** (équipe responsable, moteurs éligibles, moteur de repli) : **Flink est propriétaire de l'alerte de stock bas**, Spark des trois autres règles ; la base route l'écriture vers `alerts` (propriétaire) ou `alerts_shadow` (l'autre moteur, sans effet visible) et refuse une bascule vers un moteur non éligible ou en désaccord. Le retour au moteur de repli est immédiat. Le profil Compose `flink` doit donc être démarré avec la pile de données.

**Alertes** : les alertes **métier** (stock bas, **saturation d'entrepôt strictement au-dessus de 90 %**, échecs de paiement, pic de commandes) vivent dans le centre d'alertes du back-office ; les alertes **techniques** (worker de notifications, Airflow, Flink, services) passent par Grafana et sont routées par équipe (plateforme, données) vers le serveur de capture d'e-mails. Les deux circuits ne se mélangent jamais.

## 6. Supervision et exploitation

**Prometheus** (métriques, avec exporters NGINX et Kafka), **OpenTelemetry + Tempo** (traces), **Grafana** (trois tableaux de bord : services, données et exploitation du worker, d'Airflow et de Flink ; règles d'alerte techniques routées par équipe). Chaque service expose sa santé (liveness / readiness). Des manifestes **Kubernetes** (kind) existent pour la pile. Le dépôt impose des vérifications avant commit (secrets, en-têtes, types, tests unitaires, contrats, JUnit).

## 7. Ce qui n'est pas vérifié

Le vrai Stripe (clés de test du compte de l'utilisateur nécessaires), iOS (impossible sous Windows), les écrans du back-office et l'espace livreur **sur Android natif** (un client Keycloak mobile existe, `reloop-admin-mobile`, mais ces écrans n'ont été vérifiés qu'en web et en émulation de taille), une vraie tablette physique, Azure/Foundry (jamais exécuté), A7 (extraction de documents) non développé, l'envoi d'e-mails par un **vrai** serveur SMTP (seul le serveur de capture est exercé), les règles de fenêtre (paiements, pic de commandes) sur Flink (seul Spark les produit), la haute disponibilité du JobManager de Flink (sa perte exige un redémarrage manuel, avec reprise depuis le point de contrôle), la ventilation du chiffre d'affaires par catégorie (absente des événements) et tout indicateur de livraison côté pipeline (aucun événement de livraison publié).
