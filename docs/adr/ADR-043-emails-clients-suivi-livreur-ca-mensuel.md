# ADR-043 : e-mails aux clients, suivi du livreur sur carte, chiffre d'affaires mensuel

Date : 2026-12-18. Statut : vérifié sur la pile locale (voir `docs/evidence/experience-20261217/rapport-experience.md`).

## E-mails aux clients
- Deux messages : **commande confirmée** (au passage de la commande à PAID) et **colis pris en charge** (le livreur a le colis et vient vers le client, avec le lien de suivi).
- Les messages sont écrits dans la table `orders.customer_emails` **dans la transaction de l'événement** (clé `(commande, type)` : un rejeu n'en crée pas un second). Un expéditeur du service des commandes les envoie ensuite par SMTP avec reprise (30 s, 60 s… 10 min, abandon après 8 essais). Un serveur d'envoi arrêté ne bloque ni une commande ni une livraison.
- Destinataire : l'e-mail de la **fiche client** (le jeton ne porte pas l'e-mail de connexion). Langue : préférence du compte (ADR-042), français par défaut. Les commandes de démonstration (`is_synthetic`) n'envoient rien.
- **Transport : Mailpit (capture locale, http://127.0.0.1:18025). Aucun message ne quitte la machine.** Un envoi réel demande un compte SMTP fourni par l'utilisateur : variables `ORDERS_SMTP_HOST`, `ORDERS_SMTP_PORT`, `ORDERS_SMTP_USER`, `ORDERS_SMTP_PASSWORD`, `ORDERS_SMTP_AUTH`, `ORDERS_SMTP_STARTTLS`, `ORDERS_SMTP_FROM` dans `.env`. **Non exécuté avec un vrai serveur d'envoi.**
- Le lien du message ne contient aucun jeton : la boutique redemande la connexion.

## Suivi du livreur sur carte
- Le livreur envoie sa position (`PUT /v1/deliveries/{id}/position`) tant que le colis est chez lui (états `PICKED_UP`, `IN_DELIVERY`) ; seule la **dernière position** est gardée (aucun historique de trajet) et elle est **effacée à la remise du colis**.
- Le client lit `GET /v1/orders/{id}/tracking` : le droit est celui du détail de la commande (la commande d'un autre client est introuvable). La position n'est rendue que pendant que le colis est chez le livreur.
- La destination est le **centre de la ville** (table de 10 villes du jeu de démonstration) : aucune adresse n'est envoyée à un service de géocodage.
- Deux sources de position, toujours distinguées à l'écran : la position réelle du navigateur du livreur (autorisation demandée ; une connexion sécurisée est requise hors de l'ordinateur local) et un **trajet de démonstration**, affiché « Position simulée » au client.
- Carte : tuiles OpenStreetMap chargées par le navigateur (le service connaît donc la zone affichée), attribution affichée, aucune bibliothèque ajoutée. Usage de démonstration : un usage intensif demande un fournisseur de tuiles dédié. Application native non exécutée.

## Chiffre d'affaires mensuel
- Le rapport hebdomadaire (ADR-035) reste la référence. Le **mensuel additionne les jours du mois** pris dans les rapports hebdomadaires **courants** : mêmes définitions, aucun second calcul.
- Les jours sans rapport sont **listés** et le total est déclaré partiel ; ils ne sont jamais comptés comme des zéros. Aucun rapport = aucun montant.
- `GET /v1/reports/monthly-revenue?month=AAAA-MM` et `/file` (CSV), réservés à `admin` et `analyst` (comme l'hebdomadaire). Pas de rapport mensuel planifié ni envoyé par e-mail : à développer.
