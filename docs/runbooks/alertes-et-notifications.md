# Runbook — centre d'alertes et e-mails d'équipe

Décision de référence : [ADR-033](../adr/ADR-033-centre-d-alertes-et-notifications.md). Ce runbook se limite à l'exploitation.

## Composants
| Élément | Rôle | Où |
|---|---|---|
| `insights-service` | API des incidents, abonnements, historique | `/v1/alert-incidents`, `/v1/alert-subscriptions` (via la passerelle) |
| `notification-worker` | vide la file `notification_outbox` et envoie les e-mails | `python -m app.worker` (même image que `insights-service`) |
| `mailpit` | serveur SMTP de **capture** (rien ne quitte la plateforme) | interface : http://127.0.0.1:18025 ; SMTP interne `mailpit:1025` |
| Déclencheur `alerts_lifecycle` | ouvre, répète, résout les incidents dans la transaction du moteur | schéma `analytics` |

## Démarrage
```powershell
docker compose --profile core --profile data up -d mailpit notification-worker insights-service
```
Le worker publie ses mesures Prometheus sur le port 9110 (réseau Compose) ; son contrôle de santé Docker lit ce port. Son état se lit aussi dans la file et dans ses journaux.

## Lire l'état de la file
```powershell
docker compose --profile data logs --tail 30 notification-worker
```
États d'une notification : `PENDING` (à envoyer ou à réessayer), `SENDING`, `SENT`, `FAILED` (abandon ou refus définitif), `UNCERTAIN` (acceptation par le serveur incertaine : un doublon est possible, l'en-tête `X-ReLoop-Possible-Duplicate` le signale), `SKIPPED` (adresse de démonstration, jamais envoyée par un transport réel).

## Transport
- `INSIGHTS_NOTIFY_TRANSPORT=capture` (défaut) : tout part dans Mailpit.
- `INSIGHTS_NOTIFY_TRANSPORT=smtp` : transport réel. Il exige `INSIGHTS_SMTP_HOST`, `INSIGHTS_SMTP_PORT`, l'expéditeur, et si besoin identifiants et STARTTLS, **fournis par l'exploitant dans `.env`** (jamais dans le dépôt). Sans serveur configuré, le worker n'envoie rien et le dit (`NOT_CONFIGURED`). Les adresses de démonstration (`@reloop.example`) sont ignorées par ce transport.
- **Ce transport réel n'a jamais été exécuté** : aucun serveur ni destinataire réel n'a été fourni.

## Alertes métier et alertes techniques (deux circuits)
- **Métier** (stock bas, **saturation d'entrepôt au-dessus de 90 %**, échecs de paiement, pic de commandes) : centre d'alertes du back-office, abonnements par équipe, e-mails `ALERT-<id>` (ADR-033, ADR-036).
- **Technique** (worker de notifications, Airflow, Flink, pipeline, services) : règles Grafana étiquetées `kind=technical` et `team=platform|data`, e-mails `[TECHNIQUE · plateforme]` vers `plateforme@reloop.example` ou `[TECHNIQUE · données]` vers `donnees@reloop.example` (adresses de démonstration, serveur de capture seulement). Tableau de bord Grafana **« ReLoop — Exploitation : worker, Airflow, Flink »**. Décision : ADR-037.
- Une alerte technique ne crée **jamais** d'incident dans le centre d'alertes ; une alerte métier ne passe **jamais** par Grafana.
- Mesures du worker : `reloop_notification_queue_depth{status}`, `reloop_notification_oldest_pending_age_seconds`, `reloop_notifications_total{outcome}`, `reloop_notification_worker_last_successful_tick_timestamp_seconds`.

## Si le worker est arrêté
Les notifications restent en `PENDING` (rien n'est perdu) ; l'équipe plateforme reçoit « Worker de notifications arrêté » au bout d'environ 1 minute. Redémarrer : `docker compose --profile core --profile data up -d notification-worker` ; chaque notification en file part **une seule fois**.

## Pannes courantes
| Symptôme | Cause probable | Action |
|---|---|---|
| Notifications en `PENDING`, `last_error` = refus de connexion | Mailpit ou serveur SMTP arrêté | le worker réessaie seul (attente 30 s puis croissante jusqu'à 10 min, 5 tentatives) ; relancer le serveur suffit |
| Notification `FAILED` après 5 tentatives | panne longue | corriger la cause puis créer un nouvel envoi n'est pas automatique : c'est une décision de l'équipe (voir ADR-033, limites) |
| Aucun e-mail pour une alerte | aucun abonnement ne correspond (type, sévérité, équipe) ou abonnement désactivé | vérifier l'écran Alertes > Abonnements (administration) |
| Un incident reste « actif » alors qu'il a été « écarté » | normal : la condition dépend du moteur, pas de l'équipe | l'alerte reste visible, marquée « condition active, écartée » |

## Vérifier à la main
1. Ouvrir http://127.0.0.1:18025 : les messages `ALERT-<id>` y arrivent.
2. Dans le back-office, écran **Alertes** (administration, logistique, analyse) : compteurs, détail, historique.
3. Reproduire la chaîne de bout en bout : `tests/integration/data/test_alert_center.py` (le moteur y est joué par les mêmes instructions SQL que le pipeline).
