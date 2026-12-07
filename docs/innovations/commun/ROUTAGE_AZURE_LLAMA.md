# Routage Azure / Llama local

Deux chemins de génération :
1. Azure/Foundry avec déploiement réellement configuré et testé.
2. Runtime agent local avec Ollama ; candidat llama3.1:8b selon matériel et tests.

Les noms exacts restent configurables. Une mention dans le catalogue ne prouve pas l’accès du compte Azure. Le modèle local doit être téléchargé avant la démonstration, avec licence et ressources vérifiées.

## Contrôles de préparation

- Réponse simple en français.
- Appel d’un outil autorisé.
- Validation d’une sortie structurée.
- Contexte/mémoire et citations.
- RAM/VRAM et temps de chargement.
- Services/outils/documents réellement accessibles.

## Machine à états

AZURE_READY → AZURE_DEGRADED → LOCAL_STARTING → LOCAL_READY, ou UNAVAILABLE.
Une sonde de récupération peut ramener AZURE_READY à une frontière de requête.

Déclencheurs : indisponibilité réseau, timeout, 5xx et 429 après attente bornée.
Pas de contournement sur refus de sécurité, 401/403 ou refus métier.

Le cold start est supervisé, avec verrou et timeout. Pas de téléchargement répétitif au moment de chaque panne.

Le backend local/privé doit rester accessible. Si seul le téléphone est en ligne et le serveur local arrêté, la présence d’un modèle dans une configuration ne permet pas de répondre.

## État métier

Persist les résultats d’outils, intentions et clés d’idempotence. En cas de doute après une écriture, consulter son état au lieu de la répéter. Le provider ne décide pas quelles actions sont déjà réalisées.

Ne pas fusionner silencieusement deux réponses streamées partielles. Annoncer l’interruption/reprise et conserver une réponse identifiable.

## RAG et capacités

Le secours local utilise uniquement le corpus autorisé et disponible. Les index d’embedding de dimensions/espaces différents restent séparés. Répercuter suppressions et ACL.

Les embeddings, OCR, recommandation et prévision ne sont pas remplacés automatiquement par le LLM local. Sans OCR local, un scan peut rester non traitable. Sans corpus local, la réponse documentaire doit indiquer sa limite.

Sources :
- https://docs.ollama.com/capabilities/tool-calling
- https://docs.ollama.com/capabilities/structured-outputs
- https://ollama.com/library/llama3.1

