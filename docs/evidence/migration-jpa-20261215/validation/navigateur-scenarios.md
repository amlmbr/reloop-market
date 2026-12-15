# Parcours navigateur (Playwright, Chromium) — passe complète du 2026-12-15, images 4416498

Journal : [`navigateur.log`](navigateur.log), début 20:11:08Z, fin 20:50:46Z (2378 s, sur secteur, aucune veille), révision exécutée `9b3aa63`. Résultat : **211 réussis, 2 ignorés, 1 échec** (214 tests).

**Échec** : `admin-product-photo.spec.ts:52` (projet admin) — la photo d'un produit créé n'apparaît pas dans la boutique (`img[src*="/v1/catalog/images/"]` introuvable après 20 s). Chemin applicatif : catalog-service + MinIO (compartiment `product-images`) ; **aucun appel à un service Java n'a été identifié dans ce parcours, mais cela ne suffit pas à en établir la cause**. Relance **ciblée** du seul fichier (`navigateur-cible-photo.log`, 20:51:30Z) : 6 réussis sur 6, donc échec non reproduit ; ce n'est pas une passe complète et le résultat de la passe complète reste « 1 échec ». Cause non établie (intermittence suspectée : indexation / affichage de la boutique juste après la création) ; trace Playwright conservée localement dans `tests/e2e/test-results/` (non versionnée).

**Ignorés (2)** : `customer-stripe.spec.ts` (carte de test Stripe : pas de clé de test dans l'environnement) — paiement réel jamais exécuté, conformément aux règles du projet.

## Par fichier de scénarios

| Projet | Fichier | réussis | ignorés | échecs |
|---|---|---|---|---|
| customer | customer-assistant.spec.ts | 5 | 0 | 0 |
| customer | customer-cart-activity.spec.ts | 3 | 0 | 0 |
| customer | customer-catalog-products.spec.ts | 6 | 0 | 0 |
| customer | customer-delivery.spec.ts | 3 | 0 | 0 |
| customer | customer-design-photos.spec.ts | 6 | 0 | 0 |
| customer | customer-home-video.spec.ts | 7 | 0 | 0 |
| customer | customer-offers.spec.ts | 2 | 0 | 0 |
| customer | customer-repairs-wizard.spec.ts | 12 | 0 | 0 |
| customer | customer-repairs.spec.ts | 6 | 0 | 0 |
| customer | customer-responsive.spec.ts | 20 | 0 | 0 |
| customer | customer-shell.spec.ts | 5 | 0 | 0 |
| customer | customer-stripe.spec.ts | 0 | 2 | 0 |
| customer | customer.spec.ts | 24 | 0 | 0 |
| customer | theme-customer.spec.ts | 3 | 0 | 0 |
| admin | admin-alerts.spec.ts | 5 | 0 | 0 |
| admin | admin-assistant-navigation.spec.ts | 8 | 0 | 0 |
| admin | admin-assistant.spec.ts | 6 | 0 | 0 |
| admin | admin-deliveries.spec.ts | 2 | 0 | 0 |
| admin | admin-overview.spec.ts | 16 | 0 | 0 |
| admin | admin-product-photo.spec.ts | 5 | 0 | 1 |
| admin | admin-products.spec.ts | 7 | 0 | 0 |
| admin | admin-receipts.spec.ts | 3 | 0 | 0 |
| admin | admin-repairs.spec.ts | 9 | 0 | 0 |
| admin | admin-reports.spec.ts | 5 | 0 | 0 |
| admin | admin-responsive.spec.ts | 9 | 0 | 0 |
| admin | admin-weekly-report.spec.ts | 6 | 0 | 0 |
| admin | admin.spec.ts | 23 | 0 | 0 |
| admin | theme-admin.spec.ts | 5 | 0 | 0 |

## Scénarios demandés (commande, paiement, réservation, annulation, livraison, réparations) — tests concernés et résultat

| Résultat | Projet | Fichier | Scénario |
|---|---|---|---|
| réussi | customer | customer-assistant.spec.ts | assistant client › « Où en est ma commande ? » : lecture directe des commandes du client connecté, avec leur statut expliqué |
| réussi | customer | customer-catalog-products.spec.ts | Catalogue client : secteurs, références, fiche › fiche : identité de la référence (secteur, famille, marque, référence fabricant), caractéristiques, compatibilités sourcé |
| réussi | customer | customer-catalog-products.spec.ts | Catalogue client : champs GraphQL groupés › Stock muet : le catalogue reste affiché et chaque carte dit « Disponibilité inconnue », jamais une rupture |
| réussi | customer | customer-delivery.spec.ts | le ticket de livraison apparaît ; l'annulation exige un motif, rembourse et clôt la commande |
| réussi | customer | customer-delivery.spec.ts | une fois le colis pris par le livreur, l'annulation n'est plus proposée |
| réussi | customer | customer-delivery.spec.ts | le client suit l'affectation, la tentative échouée (type d'incident) et la livraison, sans jamais voir le livreur ; plus d'annulation après la prise en charge (1.0m) |
| réussi | customer | customer-design-photos.spec.ts | refonte : photographies et effets › accueil : photo d'ouverture en JPEG à la bonne largeur, cadre à ratio réservé, jamais rognée ni déformée |
| réussi | customer | customer-offers.spec.ts | une remise publiée suit le client de la fiche au récapitulatif (catalogue de démonstration, sans commander) |
| réussi | customer | customer-offers.spec.ts | la commande est facturée au prix remisé, puis un complément reste remisé après l'achat |
| réussi | customer | customer-repairs.spec.ts | Réparations (client) › parcours complet : propositions expliquées, rien de réservé, acceptation explicite, annulation |
| réussi | customer | customer-repairs.spec.ts | Réparations (client) › un client ne voit pas la demande d'un autre : « introuvable » |
| réussi | customer | customer-repairs.spec.ts | Réparations (client) › la pièce proposée est attribuée à un autre entre-temps : refus clair, puis nouvelle recherche |
| réussi | customer | customer-repairs.spec.ts | Réparations (client) › service indisponible : erreur visible avec nouvelle tentative explicite |
| réussi | customer | customer-repairs.spec.ts | Réparations (client) › rail « Pour votre atelier » (A4) : après une demande, seules des pièces éligibles sont proposées, avec leurs raisons |
| réussi | customer | customer-repairs.spec.ts | Réparations (client) › pièces complémentaires (A5) : le dossier garde la pièce principale et mémorise les autres, annoncées comme servant au plan d'achats |
| réussi | customer | customer-shell.spec.ts | Coque jade (client) : bureau 1440 px › réservation : un double clic sur « Accepter et réserver » n’envoie qu’UNE requête et ne réserve qu’une pièce |
| ignoré | customer | customer-stripe.spec.ts | la commande part vers la page de paiement, une carte refusée la laisse en attente, la carte de test la règle |
| ignoré | customer | customer-stripe.spec.ts | revenu sans payer, le client retrouve « Payer maintenant » dans le suivi de la commande |
| réussi | customer | customer.spec.ts | accès et connexion › l'accueil s'affiche sans connexion et n'invente aucune donnée de réparation |
| réussi | customer | customer.spec.ts | accès et connexion › catalogue, commandes et panier-commande exigent une connexion |
| réussi | customer | customer.spec.ts | accès et connexion › connexion annulée (retour arrière) : l'application reste déconnectée |
| réussi | customer | customer.spec.ts | accès et connexion › connexion PKCE réussie, aucun jeton dans le stockage du navigateur, déconnexion |
| réussi | customer | customer.spec.ts | accès et connexion › un rechargement restaure la session sans jeton stocké (redirection silencieuse prompt=none) |
| réussi | customer | customer.spec.ts | panier et commande › ajout au panier avec retour visuel, quantités, total estimé, retrait |
| réussi | customer | customer.spec.ts | panier et commande › l'ajout au panier fonctionne aussi quand l'utilisateur réduit les animations |
| réussi | customer | customer.spec.ts | panier et commande › stock insuffisant signalé dans le panier, commande bloquée, ajustement proposé |
| réussi | customer | customer.spec.ts | panier et commande › commande réussie : total serveur, panier vidé, suivi PAID, historique, liste des commandes |
| réussi | customer | customer.spec.ts | panier et commande › paiement refusé : message clair, stock rendu, panier conservé |
| réussi | customer | customer.spec.ts | panier et commande › stock épuisé entre-temps : commande annulée côté serveur, message explicite |
| réussi | customer | customer.spec.ts | panier et commande › produit archivé pendant que le panier est ouvert : ligne signalée et commande bloquée |
| réussi | customer | customer.spec.ts | panier et commande › réponse de création perdue (timeout) : résultat inconnu annoncé, relance de la MÊME demande, une seule commande |
| réussi | customer | customer.spec.ts | panier et commande › commande d'un autre client : introuvable |
| réussi | admin | admin-alerts.spec.ts | la logistique traite une alerte de stock : acquitter ne répare rien, affecter, commenter, différer ; la résolution du moteur conserve tout |
| réussi | admin | admin-alerts.spec.ts | droits : l'analyste lit sans agir, la logistique ne voit pas les paiements, le commercial n'a pas le centre d'alertes |
| réussi | admin | admin-assistant-navigation.spec.ts | navigation explicite par l’assistant › « Affiche les commandes en échec aujourd’hui » : adresse, filtres effectifs (statut ET période) et requête API |
| réussi | admin | admin-assistant-navigation.spec.ts | navigation explicite par l’assistant › « Montre-moi les commandes expédiées sur les 7 derniers jours » |
| réussi | admin | admin-assistant-navigation.spec.ts | navigation explicite par l’assistant › « Ouvre la liste des commandes annulées d’hier » |
| réussi | admin | admin-assistant-navigation.spec.ts | navigation explicite par l’assistant › « Affiche les réparations sans proposition » : filtre de statut effectif sur la liste des réparations |
| réussi | admin | admin-assistant.spec.ts | Assistant : avec le vrai modèle local › une question sur les commandes est répondue à partir de l'API, avec fournisseur, sources et étapes |
| réussi | admin | admin-deliveries.spec.ts | la logistique prépare, se fait proposer un livreur expliqué, affecte avec motif ; le livreur mène la mission jusqu'à la livraison |
| réussi | admin | admin-deliveries.spec.ts | droits : l'analyste lit sans agir, le commercial n'a pas la rubrique, le livreur n'a pas le back-office |
| réussi | admin | admin-overview.spec.ts | Back-office jade : bureau 1440 px › le lien « Commandes » reprend la fenêtre réellement utilisée par le tableau de bord : même compte que l’API, y compris pour une comman |
| réussi | admin | admin-overview.spec.ts | Back-office jade : bureau 1440 px › commande à la borne : [début, fin[ — incluse à la borne basse, exclue à la borne haute, côté page Commandes et côté API (1.0m) |
| réussi | admin | admin-overview.spec.ts | Back-office jade : bureau 1440 px › commandes aux bornes de la fenêtre du tableau de bord (horloge figée) : [T−24 h, T[ — incluse en bas, exclue en haut ; le lien transme |
| réussi | admin | admin-overview.spec.ts | Back-office jade : bureau 1440 px › droits : un compte catalogue voit la même vue mais les blocs sans droit sont annoncés « réservé », pas « 0 » ni « indisponible » |
| réussi | admin | admin-product-photo.spec.ts | Back-office : photographie à la création d'un produit › stockage d'images indisponible : le produit est bien créé et le message le dit clairement |
| réussi | admin | admin-products.spec.ts | Back-office : tableau des produits (bureau) › tableau : colonnes, vignette, référence, secteur, prix, disponibilité Stock avec son contexte de lecture, statut ; capture |
| réussi | admin | admin-products.spec.ts | Back-office : tableau des produits (bureau) › service Stock indisponible : le tableau reste utilisable, la disponibilité est signalée |
| réussi | admin | admin-repairs.spec.ts | Réparations et exemplaires (back-office) › atelier : tri par priorité, filtre d'urgence, échéance dépassée, couverture lisible |
| réussi | admin | admin-repairs.spec.ts | Réparations et exemplaires (back-office) › le commercial décide pour le client, la logistique clôture : la pièce est tracée jusqu'à l'équipement |
| réussi | admin | admin-repairs.spec.ts | Réparations et exemplaires (back-office) › l'analyste lit tout mais ne décide de rien |
| réussi | admin | admin-repairs.spec.ts | Réparations et exemplaires (back-office) › le responsable catalogue n'a pas accès aux réparations |
| réussi | admin | admin-repairs.spec.ts | Réparations et exemplaires (back-office) › logistique : réception d'un exemplaire, contrôle qualité, certification et historique immuable |
| réussi | admin | admin-repairs.spec.ts | Réparations et exemplaires (back-office) › exemplaires : le responsable catalogue lit sans pouvoir réceptionner ; le commercial n'y a pas accès |
| réussi | admin | admin-repairs.spec.ts | Back-office : correspondances sur la vue d'ensemble (extension A3) › la carte « Correspondances de pièces » lit l'API des réparations et ne réserve rien |
| réussi | admin | admin-reports.spec.ts | rapports › le commercial n'a pas le droit de lire le stock : la section est déclarée indisponible, pas à zéro |
| réussi | admin | admin-responsive.spec.ts | back-office : navigation responsive › téléphone : 5 destinations en bas (Vue, Commandes, Catalogue, Stock, Santé), extensions et déconnexion dans le tiroir |
| réussi | admin | admin-responsive.spec.ts | back-office : navigation responsive › aucun débordement horizontal de la page à 360 px (vue d'ensemble, commandes, catalogue, logistique, observabilité) |
| réussi | admin | admin-responsive.spec.ts | back-office : navigation responsive › aucun débordement horizontal de la page à 390 px (vue d'ensemble, commandes, catalogue, logistique, observabilité) |
| réussi | admin | admin-responsive.spec.ts | back-office : navigation responsive › aucun débordement horizontal de la page à 768 px (vue d'ensemble, commandes, catalogue, logistique, observabilité) |
| réussi | admin | admin-responsive.spec.ts | back-office : navigation responsive › aucun débordement horizontal de la page à 1024 px (vue d'ensemble, commandes, catalogue, logistique, observabilité) |
| réussi | admin | admin-responsive.spec.ts | back-office : navigation responsive › aucun débordement horizontal de la page à 1440 px (vue d'ensemble, commandes, catalogue, logistique, observabilité) |
| réussi | admin | admin-weekly-report.spec.ts | l'écran affiche exactement les montants stockés (il ne calcule rien) |
| réussi | admin | admin.spec.ts | Back-office : accès et rôles › commercial : peut créer une commande, pas la logistique |
| réussi | admin | admin.spec.ts | Back-office : accès et rôles › responsable catalogue : écrit le catalogue, pas les commandes, stock seul en logistique |
| réussi | admin | admin.spec.ts | Back-office : accès et rôles › logistique : réceptionne et fait avancer les commandes, ne crée pas de commande |
| réussi | admin | admin.spec.ts | Back-office : vue d'ensemble, observabilité › alerte de stock bas : un événement publié dans Kafka apparaît dans le tableau de bord (pipeline réel) |
| réussi | admin | admin.spec.ts | Back-office : vue d'ensemble, observabilité › extension non implémentée (assistant) : état « Indisponible » explicite ; réparations et approvisionnements : pages réelles |
| réussi | admin | admin.spec.ts | Back-office : commandes › liste : filtre par statut, tri et pagination exécutés par l'API |
| réussi | admin | admin.spec.ts | Back-office : commandes › cycle logistique : Payée → En préparation → Expédiée → Livrée, historique et rôles |
| réussi | admin | admin.spec.ts | Back-office : commandes › le commercial voit la Saga mais ne peut pas faire avancer une commande |
| réussi | admin | admin.spec.ts | Back-office : commandes › le commercial crée une commande pour un client : total calculé par le serveur |
| réussi | admin | admin.spec.ts | Back-office : commandes › service indisponible : erreur visible avec nouvelle tentative explicite |
| réussi | admin | admin.spec.ts | Back-office : logistique › stock : filtre « sous le seuil » exécuté par l'API |

## Scénarios qui n'existent pas dans le navigateur

* **Réservation de stock** : aucun scénario navigateur dédié (la réservation se déclenche à la commande ; elle est prouvée côté API par la suite `services` et JUnit).
* **Paiement par carte (Stripe, mode test)** : 2 scénarios existent mais sont ignorés faute de clé de test.
* Les titres ci-dessus sont ceux du journal ; un parcours « commande → paiement simulé → suivi → annulation → livraison → réparation » complet en un seul test n'existe pas : il est couvert par l'enchaînement `customer.spec`, `customer-delivery`, `admin-deliveries`, `customer-repairs`, `admin-repairs`.
