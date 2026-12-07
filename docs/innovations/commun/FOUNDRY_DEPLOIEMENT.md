# Foundry — Définition, publication et preuve

## Préparer

- Identifier le compte, l’abonnement, la région et le budget autorisés.
- Vérifier SDK/API, support des outils, modèle accessible et quotas.
- Choisir une expérience cohérente ; ne pas mélanger classic et Responses.
- Créer/versionner instructions, outils et évaluations dans le projet.
- Configurer la recherche autorisée et les ressources utiles.
- Préparer scripts/IaC idempotents et configuration sans secrets.

## Identités

Keycloak protège ReLoop. Le backend utilise séparément une identité Azure autorisée pour appeler Foundry. Une identité managée est privilégiée en hébergement Azure quand possible. Le JWT Keycloak n’est pas transmis comme s’il était un token Entra.

Les outils conservent un contexte utilisateur fiable contrôlé par le backend. Une identité technique Azure ne donne pas automatiquement accès à tous les dossiers ReLoop.

## Publication

Préparer la publication sur un endpoint d’agent/application réellement supporté. Vérifier l’identité résultante et les permissions des ressources après publication. Tester l’invocation publiée, les outils, les sources et les droits. Conserver version et possibilité de retour.

Ne pas exécuter d’opérations payantes sans périmètre de ressources/budget autorisé. Si le compte est inaccessible, fournir les scripts et documenter le blocage ; poursuivre le chemin local.

## Réseau

Le cloud ne peut pas utiliser le localhost du PC. Le chemin de function calling exécuté côté application est privilégié. Tout serveur MCP/OpenAPI distant doit être authentifié et réellement joignable.

## Preuve attendue

Nom/identifiant non secret de l’agent, version, endpoint expurgé si nécessaire, méthode d’authentification, test horodaté de réponse et d’outil, statut de publication réel, limites et rollback. Un fichier de configuration seul n’est pas une preuve de déploiement.

Sources :
- https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/function-calling
- https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/agent-applications

