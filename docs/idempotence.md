# Idempotence : les POST un par un

Contrôle du 2026-12-07 : chaque route a un test qui l'envoie deux fois à la suite et un test qui l'envoie plusieurs fois **au même instant**, sur la pile réelle. Question posée : **que se passe-t-il si la même requête arrive deux fois ?**
(double clic, renvoi après coupure réseau). Le contrat compte 44 opérations POST. La correspondance POST → test est dans `tests/contract/test_idempotency_coverage.py` : un POST ajouté
au contrat sans ces deux tests fait échouer les contrats.

## 1. Clé `Idempotency-Key` (le second envoi rejoue la première réponse)

| POST | Où la clé est gardée |
|---|---|
| `/v1/orders`, `/v1/payments`, `/v1/inventory`, `/v1/inventory/reservations`, `/v1/inventory/units/{id}/reserve` | table `idempotency_keys` du service Java propriétaire |
| `/v1/inventory/units/{id}/quality-checks` (clé facultative) | idem ; l'application d'administration l'envoie |
| `/v1/repairs`, `/v1/repairs/{id}/proposals/{pid}/accept` | table `idempotency_keys` de repairs |
| `/v1/assistant/chat`, `/v1/customer-assistant/chat` (clé facultative) | table `chat_submissions` (survit à un redémarrage) |
| `/v1/assistant/proposals`, `/v1/assistant/proposals/{pid}/execute` | colonne unique de la proposition créée ou exécutée |

Les clés valent 24 h. Les services Java les purgent périodiquement ; repairs et l'assistant suppriment la clé périmée quand elle revient.

## 2. Clé naturelle (une contrainte d'unicité empêche le doublon)

| POST | Ce qui est unique | Second envoi |
|---|---|---|
| `/v1/customers` | adresse e-mail | 409 |
| `/v1/inventory/units` | numéro de série | 409 |
| `/v1/assistant/reports` | auteur + période + filtres | le même rapport est régénéré (200) |
| `/v1/assistant/receipts` | référence du document et de chaque ligne | rejeu signalé, stock inchangé |
| `/v1/assistant/receipts/{bid}/apply` | une clé par ligne écrite dans le stock | la ligne n'est pas réécrite |
| `/v1/assistant/automations/run` | fenêtre d'exécution | « déjà traitée » |

## 3. Transition d'état (le second envoi ne trouve plus l'état attendu)

| POST | Second envoi |
|---|---|
| réservations `confirm`, `release`, `consume` | même résultat, sans second mouvement de stock |
| exemplaires `release`, `install` | même résultat |
| `/v1/orders/{id}/transitions` | même résultat |
| réparations `cancel`, `complete` | même résultat (200) |
| réparations `proposals/{pid}/reject` | 409 |
| propositions d'achat `submit`, `approve`, `reject` | 409 |
| tâches de l'assistant `cancel`, `resume` (personnel et client) | 409 |
| `actions/{id}/ack` (personnel et client) | 409 |
| réceptions `cancel`, `lines/{line_ref}/reject`, `revalidate` | aucun mouvement de stock ; le motif ou la validation est réécrit |

## 4. Répétition assumée

| POST | Effet d'un second envoi |
|---|---|
| `/v1/repairs/{id}/match` | une nouvelle recherche ; **si rien n'a changé, rien n'est écrit** (ni historique, ni événement) |
| `providers/{name}/probe` | un second test du fournisseur ; aucune donnée métier |
| `/v1/auth/token`, `/v1/auth/refresh` | refusé (400) : un code et un refresh token ne servent qu'une fois |
| `/v1/auth/logout` | même résultat (204) |

## Envois simultanés

Six requêtes identiques sont libérées au même instant par une barrière (`tests/integration/burst.py`). Exigé : aucune réponse 5xx et **un seul effet**
(stock, historique, événements, lignes en base). Selon la route, les envois perdants reçoivent la même réponse ou un 409.

Cas particulier : deux messages identiques à l'assistant au même instant peuvent recevoir `409 REQUEST_IN_PROGRESS` ; renvoyé ensuite avec la même clé,
le message retrouve la tâche déjà créée.

## Défauts trouvés et corrigés

| Route | Ce qui se passait | Correction | Test |
|---|---|---|---|
| `/v1/repairs/{id}/complete` (et `cancel`) | deux clôtures simultanées : deux lignes d'historique, deux événements `repair.completed` | l'état est revérifié après le verrou | `repairs/test_repairs.py` |
| `/v1/repairs/{id}/proposals/{pid}/accept` | **double clic : les envois perdants rendaient au stock l'exemplaire que le gagnant venait de réserver** | la même décision déjà enregistrée est rejouée, sans libération | `repairs/test_burst_repairs.py` |
| `/v1/repairs` (vu à la lecture du code, non reproduit) | deux écritures de la même clé d'idempotence pouvaient finir en erreur 500 | `ON CONFLICT DO NOTHING`, puis relecture de la clé | `repairs/test_burst_repairs.py` |

## Limites

Un test d'envois simultanés ne prouve pas l'absence de course : il en détecte quand l'ordonnancement les provoque. La purge planifiée est testée sur
les trois services Java.

## Deux instances par service (2026-12-08)

`docker-compose.replicas.yml` démarre deux copies de chaque service derrière un répartiteur qui reprend les ports habituels : les fichiers d'envois simultanés
et de rejeux passent sans changement, les deux copies reçoivent des demandes, aucune réponse 5xx
([preuve](evidence/deux-instances-20261208.txt)). Le service de paiement n'y reçoit aucun POST par le répartiteur (il est appelé par les commandes, sur
le réseau interne).

Seul état gardé en mémoire : les tâches en cours de l'assistant. Corrigé pour plusieurs instances :

| Ce qui se passait | Correction | Test |
|---|---|---|
| une instance qui démarrait marquait **toutes** les tâches en cours comme interrompues | signe de vie en base ; seule une tâche muette depuis 30 s est interrompue | `assistant/test_task_heartbeat.py`, `tests/replicas` |
| une annulation reçue par une autre instance n'arrêtait pas le travail | l'instance qui exécute relit l'état à chaque signe de vie et à chaque étape | `tests/unit/test_several_instances.py` |
| un arrêt normal du service pouvait afficher « annulée par l'utilisateur » | les tâches sont marquées interrompues avant l'arrêt | `tests/unit/test_several_instances.py` |

Une tâche dont l'instance disparaît devient « interrompue » : elle n'est pas reprise automatiquement.
