# Idempotence : les POST un par un

Contrôle du 2026-12-07 : chaque route a un test qui l'envoie deux fois sur la pile réelle. Question posée : **que se passe-t-il si la même requête arrive deux fois ?**
(double clic, renvoi après coupure réseau). Le contrat compte 45 opérations POST. La correspondance POST → test est dans `tests/contract/test_idempotency_coverage.py` : un POST ajouté
au contrat sans test de rejeu fait échouer les contrats.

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
| `providers/{name}/probe`, `local/probe` (dépréciée) | un second test du fournisseur ; aucune donnée métier |
| `/v1/auth/token`, `/v1/auth/refresh` | refusé (400) : un code et un refresh token ne servent qu'une fois |
| `/v1/auth/logout` | même résultat (204) |

## Défaut trouvé et corrigé pendant ce contrôle

Deux clôtures **simultanées** d'une réparation écrivaient deux lignes d'historique et deux événements `repair.completed` : l'état n'était pas
revérifié après le verrou. Corrigé (même garde sur `cancel`) et couvert par `tests/integration/repairs/test_repairs.py`.

## Limite

Les tests rejouent des envois successifs ; les envois **simultanés** ne sont testés que pour les commandes, les réservations, les paiements
et la clôture d'une réparation. La purge planifiée est testée sur les trois services Java.
