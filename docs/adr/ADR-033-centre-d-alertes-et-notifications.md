# ADR-033 — Centre d'alertes, droits par rôle et e-mails d'équipe

Statut : acceptée, 2026-12-10. Réalisé et vérifié sur la pile réelle (serveur de capture SMTP) ; transport SMTP réel **non exécuté** (aucun serveur ni destinataire fournis).

## Contexte
Les alertes existaient comme lignes `analytics.alerts` écrites par le pipeline Spark (`active` vrai/faux). Il manquait : un traitement humain (acquitter, affecter, commenter, différer), l'historique, les droits par rôle, des notifications, et une séparation entre « la condition métier » et « ce que l'équipe en a fait ».

## Décisions
- **Deux dimensions distinctes.** Condition : `ACTIVE | RESOLVED`, décidée **uniquement** par le moteur de la règle. Traitement : `UNACKNOWLEDGED | ACKNOWLEDGED | ASSIGNED | DEFERRED`, décidé par l'équipe. Acquitter, affecter ou différer ne changent jamais la condition. Écarter une alerte dont la condition est encore active est une **dérogation de l'administration** : motif obligatoire, conservé, et l'alerte **reste visible** comme « condition active, écartée ».
- **Incident = une apparition de la condition.** Le cycle de vie est dérivé **par la base**, dans la transaction du moteur, par un déclencheur sur `alerts` (fonction `SECURITY DEFINER`, propriétaire du schéma) : condition apparue → un incident ouvert + e-mails mis en file ; même condition réécrite (rejeu, doublon, redémarrage) → compteur d'occurrences, aucun nouvel incident, aucun e-mail ; condition disparue → incident résolu (historique et acquittements conservés) + e-mail de résolution ; réapparition → **nouvel** incident. Index unique : un seul incident ouvert par condition. Ceci rend le centre **indépendant du moteur** (Spark aujourd'hui ; Flink pour les règles qui lui seront attribuées) : tout moteur qui écrit `alerts` obtient le même cycle de vie. Le rôle d'écriture du pipeline n'a aucun droit sur les tables d'incidents.
- **Droits par rôle ET par type** (`alert_rules.py`, revérifiés pour chaque incident ; un incident hors périmètre est « introuvable ») : stock bas et saturation → administration et logistique (traitent), analyse (lit) ; échecs de paiement et pic de commandes → administration (traite), analyse (lit) ; dérogation → administration ; client, livreur, commercial, responsable catalogue → aucun accès ; l'analyse ne voit ni adresses ni état d'envoi des e-mails.
- **E-mails : outbox transactionnelle + worker.** `notification_outbox` est écrite dans la transaction du moteur (clé logique `incident:transition:rang:abonnement` unique : jamais deux e-mails pour la même transition). Le worker (`python -m app.worker`, service `notification-worker`) vide la file, SANS jamais ralentir ni arrêter Kafka, Spark ou Flink. Tentatives bornées (5) avec attente croissante (30 s … 10 min), disjoncteur par tour, états explicites `PENDING | SENDING | SENT | FAILED | UNCERTAIN | SKIPPED`. Une panne SMTP laisse les notifications en attente et elles partent au retour du serveur.
- **Pas d'exactly-once de réception.** Si l'acceptation par le serveur est incertaine (coupure pendant l'envoi), l'état est `UNCERTAIN`, la nouvelle tentative porte `X-ReLoop-Possible-Duplicate: true` et le risque de doublon est assumé et documenté.
- **Abonnements** (`alert_subscriptions`, administration seulement) : équipe → adresse validée → types, sévérité minimale, résolution notifiée ou non, rappel après N minutes (5 à 1440). Aucune adresse inventée, jamais « tous les utilisateurs ». Les adresses de démonstration (`@reloop.example`, `is_synthetic`) ne partent **jamais** par un transport réel.
- **Rappels et reports bornés** : deux rappels au plus par incident non acquitté (ni différé ni écarté) ; un report dure 7 jours au plus et rend l'incident à l'équipe à l'échéance.
- **Contenu d'un e-mail** : référence `ALERT-<id>`, type, sévérité, date du fait (heure de Paris), objet, constat, action attendue, équipe responsable, lien vers l'écran **authentifié** du back-office. Aucun jeton, aucun identifiant superflu ; le HTML est échappé.
- **Transport** : `INSIGHTS_NOTIFY_TRANSPORT=capture` (défaut, Mailpit, aucun message ne quitte la plateforme) ou `smtp` (réel) qui exige un serveur configuré (`INSIGHTS_SMTP_HOST`, port, identifiants, STARTTLS) ; sans cela le worker n'envoie rien et le dit (`NOT_CONFIGURED`).

## Seuils (règles des moteurs)
`LOW_STOCK` : stock disponible **inférieur ou égal** à `LOW_STOCK_UNITS` (5 par défaut) ; critique à 0 ou moins. La saturation d'entrepôt (strictement au-dessus de 90 %) existe comme **type** d'alerte mais **aucun moteur ne la produit encore** : les événements de mouvement de stock ne portent pas la capacité de l'entrepôt (à étendre avec le contrat du producteur, étape Flink).

## Preuves
Unitaires insights-service (règles, rendu des e-mails, calendrier, classement des échecs, worker, disjoncteur) ; intégration `tests/integration/data/test_alert_center.py` (ouverture et destinataires, doublon, résolution et réapparition, condition ≠ traitement, dérogation visible, droits par rôle et par type, rejeu, report échu, abonnements, rappels bornés, panne SMTP puis reprise, historique des notifications, indépendance du moteur, envois simultanés) ; e2e `admin-alerts.spec.ts` ; contrats OpenAPI et couverture d'idempotence.

## Limites
- Flink et l'architecture Lambda ne sont **pas** réalisés (étape suivante) ; la règle de saturation n'a pas de moteur.
- Pas d'escalade vers une autre équipe (rappels bornés seulement) ; pas de notification des clients ni des livreurs.
- Le transport SMTP réel n'a jamais été exécuté.
- Les ~4 900 alertes actives antérieures à la migration (données de démonstration du pipeline) ont chacune un incident, sans e-mail rétroactif.
