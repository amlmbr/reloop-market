# Guide — secours local Llama (Ollama)

Vérifié sur cette machine (Windows 11, Docker Desktop, Ollama sur l'hôte, `llama3.2:latest`) : le conteneur `assistant-service` joint Ollama par `host.docker.internal:11434` et obtient des appels d'outils corrects.

## Prérequis (à faire une fois, par un humain)

1. Installer Ollama sur l'hôte et le laisser tourner (le service n'en démarre aucun et **ne télécharge jamais de modèle**, plusieurs Go).
2. Installer le modèle : `ollama pull llama3.2:latest` (le nom doit correspondre à `ASSISTANT_LOCAL_MODEL`, défaut `llama3.2:latest`).
3. Ne pas exposer Ollama hors de la machine (pas de `OLLAMA_HOST=0.0.0.0` sur un réseau ouvert) : seul le conteneur l'atteint, via l'hôte Docker.

## Vérifier

```bash
python scripts/up.py                     # ou : docker compose --profile core up -d --build assistant-service
```
Puis dans l'application, page **Assistant** : badge « Llama local : prêt » et « appel d'outils testé » (résultat d'un test réel au démarrage), ou `GET /v1/assistant/status` (`local.state`, `local.capabilities`).

| État affiché | Cause | Action |
|---|---|---|
| `READY` | modèle installé et joignable | — |
| `MODEL_MISSING` | Ollama répond mais le modèle n'est pas installé | `ollama pull llama3.2:latest` |
| `UNREACHABLE` | Ollama arrêté, ou hôte Docker inaccessible | lancer Ollama ; sous Linux, ajouter `--add-host=host.docker.internal:host-gateway` ou définir `ASSISTANT_OLLAMA_URL` |

## Comportement à connaître

- **Démarrage à froid** : la première réponse peut prendre environ une minute (chargement en mémoire) ; c'est pourquoi le chat est une tâche asynchrone. Mesures observées ici : 6–28 s une fois chaud.
- **Capacités** : seul un test réel (réponse + appel d'outil) active le badge « appel d'outils testé ». Un modèle sans appel d'outils fonctionnel serait signalé « non fonctionnel » et l'assistant resterait limité.
- **Qualité** : un modèle de 3 milliards de paramètres se trompe : il peut oublier un filtre, écrire un appel d'outil en texte ou proposer une route sans paramètres. Les garde-fous (outils filtrés par rôle et par intention, validation stricte des arguments, route refusée par le serveur, réponse reconstituée depuis les sources) limitent les conséquences ; ils ne rendent pas le modèle fiable. Voir `evaluation.md`.
- **Pas d'Azure → pas de bascule** : sans configuration Foundry, le local est le seul chemin et l'interface l'affiche (« Azure : non configuré »).
