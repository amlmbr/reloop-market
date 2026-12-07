"""Métriques Prometheus d'assistant-service. Les étiquettes sont des CATÉGORIES (fournisseur, outil, état) : jamais de texte d'utilisateur, d'identifiant ni de contenu de document."""
from prometheus_client import Counter, Gauge, Histogram

REQUESTS = Counter("assistant_http_requests_total", "Requêtes HTTP", ["method", "path", "status"])
LATENCY = Histogram("assistant_http_request_duration_seconds", "Durée des requêtes", ["path"], buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
TASKS = Counter("assistant_tasks_total", "Tâches de l'assistant par état final", ["state", "provider"])
TASK_SECONDS = Histogram("assistant_task_duration_seconds", "Durée d'une tâche", ["provider"], buckets=(1, 2, 5, 10, 20, 40, 80, 160, 300))
TOOL_CALLS = Counter("assistant_tool_calls_total", "Appels d'outils", ["tool", "status"])
FAILOVERS = Counter("assistant_provider_failovers_total", "Basculements de fournisseur", ["cause"])
UI_ACTIONS = Counter("assistant_ui_actions_total", "Actions d'interface par état d'accusé", ["state"])
PROPOSALS = Counter("assistant_proposal_transitions_total", "Transitions des brouillons d'achat", ["to_status"])
PROVIDER_STATE = Gauge("assistant_provider_ready", "1 si le fournisseur est prêt", ["provider"])
PROVIDER_CALLS = Counter("assistant_provider_calls_total", "Appels aux modèles par fournisseur réel et issue", ["provider", "outcome"])
PROVIDER_LATENCY = Histogram("assistant_provider_call_duration_seconds", "Durée d'un appel au modèle", ["provider"], buckets=(0.25, 0.5, 1, 2, 5, 10, 20, 40, 80, 160))
TOKENS = Counter("assistant_tokens_total", "Jetons rapportés par les fournisseurs (in, out, cached) ; seulement quand le fournisseur les rapporte", ["provider", "kind"])
DUPLICATES_PREVENTED = Counter("assistant_duplicates_prevented_total", "Doublons évités (rejeu d'une réception, d'une clé d'idempotence ou d'une fenêtre d'automatisation)", ["kind"])
AUTOMATION_RUNS = Counter("assistant_automation_runs_total", "Exécutions d'automatisations par état", ["automation", "state"])
CACHE = Counter("assistant_cache_total", "Caches de l'assistant (réponse, documentaire) : hit ou miss", ["cache", "result"])
