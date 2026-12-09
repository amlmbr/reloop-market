"""Configuration d'assistant-service (variables d'environnement ASSISTANT_*). Aucun secret par défaut ; rien n'est « prêt » tant que ce n'est pas configuré ET testé.

Trois identités DISTINCTES : l'utilisateur Keycloak (jeton validé ici et rejoué vers la passerelle), le service lui-même (aucun compte technique : il agit AVEC les droits
de l'utilisateur) et l'identité Azure/Entra servant à appeler Foundry (jamais le jeton Keycloak, jamais exposée au navigateur).
"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ASSISTANT_", env_file=None, extra="ignore")

    # PostgreSQL : UNIQUEMENT le rôle assistant_svc (schéma assistant).
    pg_host: str = "127.0.0.1"
    pg_port: int = 55432
    pg_user: str = "assistant_svc"
    pg_password: str = Field(default="", repr=False)
    pg_db: str = "reloop"

    # Jetons entrants (Keycloak).
    issuer: str = "http://localhost:18080/realms/reloop"
    jwks_url: str = "http://127.0.0.1:18080/realms/reloop/protocol/openid-connect/certs"
    audience: str = "reloop-api"
    allowed_algorithms: list[str] = ["RS256"]
    leeway_seconds: int = 5

    # Les outils appellent la PASSERELLE avec le jeton de l'utilisateur : les droits et le contrôle d'objet sont ceux de l'utilisateur.
    gateway_url: str = "http://127.0.0.1:18081"
    tool_timeout_seconds: float = 15.0
    tool_result_max_chars: int = 6000          # sortie d'outil bornée avant d'être montrée au modèle
    max_tool_rounds: int = 4
    max_tools_per_round: int = 3
    task_timeout_seconds: float = 240.0
    task_heartbeat_seconds: float = 3.0        # signe de vie des tâches en cours ; délai maximal pour voir une annulation faite sur une autre instance
    task_stale_seconds: float = 30.0           # sans signe de vie pendant ce temps : l'instance a disparu, la tâche devient « interrompue »

    # Routage des fournisseurs : auto (Azure d'abord, local en secours), azure, local.
    provider_mode: str = "auto"
    azure_retry: int = 1                        # nouvelle tentative bornée avant bascule (timeout, 5xx)
    azure_retry_after_budget_seconds: float = 8.0   # attente maximale d'un Retry-After (429) avant de basculer
    breaker_failures: int = 3                   # ouvertures du disjoncteur Azure
    breaker_open_seconds: float = 60.0          # sonde de récupération après ce délai
    local_start_timeout_seconds: float = 120.0

    # Local : Ollama (modèle DÉJÀ installé ; aucun téléchargement à la volée). llama3.1:8b est le candidat du cahier des charges mais n'est pas installé ici.
    ollama_url: str = "http://127.0.0.1:11434"
    local_model: str = "llama3.2:latest"
    local_timeout_seconds: float = 180.0
    local_num_ctx: int = 8192
    embedding_model: str = ""                    # modèle d'embedding Ollama pour le RAG (ex. bge-m3) ; vide = recherche par mots-clés
    embedding_min_similarity: float = 0.45           # choisi par ml/eval_rag.py sur les questions de réglage
    rag_model: str = ""                         # modèle fine-tuné (Ollama) qui rédige les réponses documentaires ; vide = extrait ou modèle général
    local_max_tokens: int = 800                 # plafond de jetons générés par appel (réponse en français ou appel d'outil : quelques dizaines à centaines de jetons)

    # Azure / Foundry : tout est vide tant que rien n'est configuré (alors l'état affiché est « non configuré », jamais « prêt »).
    foundry_endpoint: str = ""
    foundry_deployment: str = ""
    foundry_api_version: str = ""
    foundry_auth: str = "entra"                 # entra | api_key
    foundry_api_key: str = Field(default="", repr=False)
    foundry_timeout_seconds: float = 60.0

    # Automatisations planifiées : identité de SERVICE dédiée (client Keycloak, client_credentials). Vide = NOT_CONFIGURED : l'ordonnanceur ne démarre pas et rien ne tourne en silence.
    automation_client_id: str = ""
    automation_client_secret: str = Field(default="", repr=False)
    automation_token_url: str = "http://127.0.0.1:18080/realms/reloop/protocol/openid-connect/token"
    automation_tick_seconds: int = 60
    automation_report_hour: int = 6             # heure (Europe/Paris) à partir de laquelle la fenêtre de la veille / de la semaine précédente est échue

    # Second déploiement Azure (facultatif) : NOT_CONFIGURED tant qu'il n'est pas renseigné. Ne pas confondre « déploiement de modèle Azure » et « agent Foundry » : seul l'accès au modèle est utilisé ici.
    foundry2_endpoint: str = ""
    foundry2_deployment: str = ""
    foundry2_api_version: str = ""
    foundry2_auth: str = "entra"
    foundry2_api_key: str = Field(default="", repr=False)
    foundry2_daily_token_cap: int = 0

    # OpenRouter (facultatif, NOT_CONFIGURED sans clé). Par défaut SEULES les données « public » peuvent y partir : jamais de données internes ou personnelles sans décision explicite.
    openrouter_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = ""
    openrouter_api_key: str = Field(default="", repr=False)
    openrouter_data_classes: str = "public"
    openrouter_daily_token_cap: int = 0

    # Limites d'une tâche : étapes (tours d'outils), durée, jetons, coût estimé. Au-delà : réponse PARTIELLE explicite, jamais un échec silencieux.
    task_max_tokens: int = 60000
    task_max_cost_eur: float = 0.0              # 0 = pas de plafond de coût
    price_in_per_1k_eur: float = 0.0            # tarif des fournisseurs distants (à renseigner) ; le modèle local est gratuit
    price_out_per_1k_eur: float = 0.0

    # Contexte et cache : budget de jetons de l'historique envoyé au modèle (au-delà : résumé contrôlé), durée de vie du cache de réponses documentaires.
    context_budget_tokens: int = 6000
    response_cache_ttl_seconds: float = 600.0

    # Mémoire.
    retention_days: int = 30
    history_messages: int = 12
    action_ttl_seconds: int = 900
    proposal_ttl_hours: int = 24


@lru_cache
def get_settings() -> Settings:
    return Settings()
