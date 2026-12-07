# ADR-019 — Routeur LLM avec fallback, contexte, mémoire et caches

Statut : accepté (2026-11-25). Complète `docs/innovations/commun/ROUTAGE_AZURE_LLAMA.md`.

## 1. Routeur : étendre le routeur existant plutôt qu'ajouter LiteLLM
**Besoin** : fournisseurs configurables (Azure principal, second déploiement Azure, local Ollama, OpenRouter facultatif), capacités déclarées *et testées*, choix par tâche / capacités / disponibilité / budget / politique de données, délais, tentatives bornées, disjoncteur, repli seulement sur erreur technique, jamais de contournement d'un refus, explication de ce qui s'est passé sans secret.

**Retenu** : extension de `ProviderRouter` (`app/services/router.py`) — chaîne ordonnée *Azure → fournisseurs supplémentaires (`azure2`, `openrouter`) → local*, chacun avec sa propre politique, son plafond de jetons par jour et son disjoncteur.
- Repli **uniquement** sur indisponibilité (timeout, réseau, 5xx, 429 après attente bornée). 401/403 et filtre de contenu : **aucun** repli (testé sur le principal et sur le second).
- **Politique de données** : le public « personnel » envoie la classe `internal`, le public « client » la classe `personal`. Chaque fournisseur déclare les classes admises ; OpenRouter n'admet que `public` par défaut, donc aucune donnée interne n'y part (testé : zéro requête, zéro contenu envoyé). Changer de fournisseur ne contourne ni droit ni règle métier : les outils s'exécutent dans l'agent avec le jeton de l'utilisateur, quel que soit le fournisseur.
- **Capacités** : l'appel d'outils n'est autorisé pour un fournisseur supplémentaire qu'après une **sonde réelle** (`POST /v1/assistant/providers/{name}/probe`, administrateur) ; sinon il est sauté (`capability_untested`) — jamais deviné.
- **Budget** : plafond de jetons quotidien par fournisseur ; coût estimé par tâche avec tarifs configurés (le local est gratuit). Une limite atteinte donne une réponse **partielle** explicite.
- **Journal** (`provider_calls`) : fournisseur réellement utilisé, tentative, issue, motif, délai, jetons rapportés, jetons servis par le cache du fournisseur, troncature. Jamais de contenu de message ni de secret (testé : les réglages n'exposent pas la clé). Métriques Prometheus : appels, délais, jetons, bascules, doublons évités, exécutions d'automatisation, caches.
- **Erreur explicite** : si rien n'est admissible, `AllProvidersUnavailable` liste chaque cause (« azure : … ; openrouter : politique de données … ; local : … ») ; la tâche échoue avec ce texte, ou — si le local répond — le mode dégradé est signalé.
- Azure : **déploiement de modèle** seulement (Chat Completions, outils exécutés par notre backend). Pas d'« agent Foundry » : confondre les deux serait une fausse déclaration. Azure et le second déploiement restent `NOT_CONFIGURED` ici (aucun accès fourni).

**LiteLLM — évaluation.** LiteLLM comme routeur interne auto-hébergé (NGINX restant la passerelle publique) offrirait le catalogue de fournisseurs, les plafonds de budget et le repli déclaratif. Écartée pour cette phase : (1) il ajoute un service et un arbre de dépendances important pour un besoin déjà couvert à quatre fournisseurs ; (2) la politique qui compte ici — classe de données par public, absence de contournement d'un refus, sonde de capacités, journal sans contenu — est **applicative** et devrait de toute façon être codée devant lui ; (3) un proxy tiers verrait le contenu de toutes les requêtes. **Essai réel : non réalisé.** L'installation de `litellm[proxy]==1.74.0` dans un environnement isolé a échoué deux fois (connexion coupée par l'intermédiaire TLS : `InvalidChunkLength`) ; l'évaluation repose donc sur la lecture de la documentation et du besoin, pas sur une exécution. À reconsidérer si plus de trois fournisseurs distants sont réellement configurés.

## 2. Contexte et mémoire (`app/services/context.py`)
- **Historique canonique**, indépendant du fournisseur (messages `{role, content}`, appels d'outils et résultats autorisés). Au changement de fournisseur, le contexte est reconstruit : consigne et contraintes, **actions déjà exécutées** (brouillon, rapport, réception — lues dans le journal des outils) et dernière demande sont conservées ; un outil déjà exécuté dans la tâche n'est pas rejoué (cache par tâche + clés d'idempotence stables, fondées sur l'identifiant de tâche).
- **Budget** de jetons : au-delà, **résumé contrôlé produit par le code** (liste extractive des demandes précédentes, annoncé comme tel) + derniers messages ; le modèle ne résume pas, donc n'invente rien.
- **Préférences explicites** : table `user_preferences` (langue, période, format, détail), supprimables, jamais déduites.
- **Reprise** : une tâche `interrupted` se reprend sous le même identifiant ; aucune écriture n'est doublée.

## 3. Caches — séparés et nommés
| Cache | Contenu | Isolation / invalidation |
|---|---|---|
| Historique de conversation | messages | propriétaire + public ; rétention 30 j |
| Cache de réponses | réponses **documentaires** terminées, sans action | clé = utilisateur, public, rôles, version du corpus, politique, fournisseur ; TTL 10 min ; sources revérifiées contre les droits actuels avant de servir |
| Cache du fournisseur (prompt caching) | géré par Azure | jamais partagé ; seuls les `cached_tokens` **rapportés** sont mesurés (Ollama n'en rapporte pas : 0 mesuré, rien d'inventé) |
Jamais en cache : prix, disponibilité, stock, commande, brouillon, réponse partielle ou sans source (testé). Un prix ou un stock est relu dans l'API au moment de répondre et d'écrire.

## Limites
Cache de réponses en mémoire du processus (perdu au redémarrage, non partagé entre réplicas) ; mesure du prompt caching Azure non vérifiée sur un compte réel ; tarifs à renseigner pour un coût estimé non nul.
