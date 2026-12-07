-- ReLoop Market - privilèges fins appliqués APRÈS les migrations Flyway (idempotent).
-- Les privilèges par défaut (01-roles-and-schemas.sql) donnent SELECT/INSERT/UPDATE.
-- Ici : DELETE uniquement là où le métier l'exige (purge des clés d'idempotence expirées
-- et des événements d'outbox déjà publiés). Les autres tables sont conservées pour l'historique.

\set ON_ERROR_STOP on
\connect reloop

GRANT DELETE ON orders.idempotency_keys,    orders.outbox_events    TO orders_svc;
GRANT DELETE ON inventory.idempotency_keys, inventory.outbox_events TO inventory_svc;
GRANT DELETE ON payments.idempotency_keys,  payments.outbox_events  TO payments_svc;

GRANT DELETE ON repairs.idempotency_keys, repairs.outbox_events TO repairs_svc;

-- assistant : suppression d'une conversation par son propriétaire (messages, tâches, appels d'outils et actions en cascade) ; rétention.
GRANT DELETE ON assistant.conversations, assistant.messages, assistant.tasks, assistant.tool_calls, assistant.ui_actions TO assistant_svc;
-- Préférences explicites : l'utilisateur doit pouvoir les SUPPRIMER (une préférence supprimée n'existe plus).
GRANT DELETE ON assistant.user_preferences TO assistant_svc;
GRANT DELETE ON assistant.chat_submissions TO assistant_svc;

-- Traçabilité IMMUABLE : contrôles qualité, historiques d'exemplaire et de réparation sont append-only pour les services
-- (le rôle d'exécution peut les lire et y ajouter, jamais les modifier ni les supprimer).
REVOKE UPDATE, DELETE ON inventory.quality_checks, inventory.unit_events FROM inventory_svc;
REVOKE UPDATE, DELETE ON repairs.repair_events FROM repairs_svc;
-- Basculements de fournisseur et historique des brouillons d'achat : append-only.
REVOKE UPDATE, DELETE ON assistant.provider_events, assistant.proposal_events FROM assistant_svc;

-- Les vues de lecture héritent des privilèges SELECT par défaut ; rien d'autre à accorder.
