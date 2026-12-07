# Configuration à renseigner

Ce sont des paramètres de conception, pas une configuration prouvée fonctionnelle. Les endpoints/versions exacts dépendront de l’environnement réel.

```dotenv
AI_PROVIDER_MODE=auto
FOUNDRY_PROJECT_ENDPOINT=
FOUNDRY_AGENT_ENDPOINT=
FOUNDRY_AGENT_NAME=reloop-internal-assistant
FOUNDRY_AGENT_VERSION=
AZURE_MODEL_DEPLOYMENT=
FOUNDRY_API_VERSION=
OLLAMA_BASE_URL=http://ollama:11434
LOCAL_MODEL=llama3.1:8b
LOCAL_FALLBACK_ENABLED=true
LOCAL_MODEL_PRELOADED=false
KEYCLOAK_ISSUER=
RELOOP_API_AUDIENCE=
```

Le nom de service `ollama` suppose un réseau Compose correspondant ; sur un hôte il faut configurer l’adresse appropriée. Ne pas exposer directement le port d’inférence au public.

Les paramètres de démarrage du runtime, délais, retries, nombre d’outils et budget sont centralisés et bornés. Définir leur valeur après tests matériel.

Les secrets et credentials ne figurent pas dans ce fichier. L’identité Azure ne se résume pas à une API key : choisir le mode d’authentification supporté par l’endpoint réellement retenu.

Le registre de capacités contient par provider/modèle :
- identifiant/version ;
- génération ;
- outils ;
- sorties structurées ;
- vision éventuelle ;
- limite de contexte testée ;
- date de test ;
- statut et limitations.

Les modèles d’embedding et espaces d’index sont configurés séparément.

