# Architecture commune proposée

Ce schéma représente la conception cible. Il ne prouve pas son déploiement.

```mermaid
flowchart TD
    UI["ReLoop web / mobile"] --> K["Keycloak"]
    UI --> B["Façade assistant FastAPI"]
    B --> R["Routage et mémoire"]
    R --> F["Agent Microsoft Foundry"]
    R --> L["Agent local Ollama / Llama"]
    F --> T["Registre d’outils contrôlés"]
    L --> T
    T --> API["API métier et recherche autorisée"]
    T --> U["Actions UI validées"]
    U --> UI
```

Keycloak authentifie l’utilisateur ; le backend vérifie son identité et ses droits. Le backend possède son propre accès Azure autorisé. Les clés serveur ne vont pas dans Expo et les rôles ne sont pas déduits du texte du LLM.

Les outils sont exécutés par la façade sous contexte utilisateur vérifié. Les API métier restent seules responsables des transactions et contraintes. Les agents ne reçoivent pas d’outil SQL arbitraire.

Le chemin principal utilise un agent Foundry réellement défini/versionné. La publication et les éventuelles limites preview doivent être vérifiées. Le runtime local est un second chemin piloté par notre backend, avec les mêmes règles.

L’historique utile, les actions et approbations sont persistés dans le domaine de l’assistant. Une API Foundry publiée peut avoir des capacités de mémoire différentes de l’endpoint de développement : ne pas supposer que toutes les API sont identiques.

Les actions UI sont une navigation contrôlée de ReLoop. Elles ne constituent pas une prise de contrôle du système d’exploitation.

