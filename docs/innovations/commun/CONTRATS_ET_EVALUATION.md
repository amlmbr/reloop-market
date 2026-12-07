# Contrats et évaluation

Créer des contrats versionnés pour chat, sources, outils, progression, actions UI, approbations, recommandations, extraction et prévision.

## Sortie de chat

- request/conversation/message ids.
- Texte de réponse.
- Références documentaires et API.
- Provider et modèle effectivement utilisés.
- Mode normal ou dégradé et limites.
- Propositions d’actions typées.
- État final et correlation_id.

Les sources documentaires portent version/page/section ou chunk autorisé. Les résultats API portent fetched_at et filtres effectifs. Les permissions sont appliquées avant exposition au modèle.

## Mémoire

Messages utiles et états d’exécution uniquement ; aucune chaîne de pensée interne. Propriété, rétention, effacement et contrôle d’accès. Le client ne choisit pas l’identité d’un autre utilisateur.

## Validation des actions

Ledger persistant et clés d’idempotence. Approbation liée au contenu/version, acteur et expiration. Accusé d’exécution frontend pour navigation, résultat d’API pour écriture. Les modèles proposent ; le serveur autorise.

## Tests transversaux

- Deux utilisateurs et absence de fuite de conversation/documents.
- Instruction malveillante dans une fiche technique.
- Outil et route inconnus.
- Citation inexistante ou document révoqué.
- Refus 401/403 sans bascule de contournement.
- Azure timeout et 429 simulés au transport.
- Runtime local froid/prêt/absent et capacités insuffisantes.
- Bascule après une action déjà exécutée.
- Approbation altérée ou expirée.
- Cache de recommandation périmé revérifié à la réservation.

## Métriques

Séparer mesures de qualité, sécurité, latence et coût. La précision du retrieval et la qualité du texte ne prouvent pas la réussite d’une action métier. Mesurer aussi la bonne API appelée, ses arguments, son autorisation et son résultat.

Ne pas présenter une mesure synthétique comme une performance terrain.

