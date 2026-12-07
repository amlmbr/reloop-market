# Actions d’interface

## Types autorisés

- navigate : ouvrir une route connue.
- apply_filters : appliquer des filtres typés.
- open_detail : sélectionner un objet autorisé.
- prefill_draft : préparer des champs non soumis.
- highlight_section : mettre en évidence une section connue.

Une route est référencée par un identifiant déclaré dans le code. Aucune URL arbitraire, eval, JavaScript libre ou exécution shell.

## Cycle

1. Proposition du modèle.
2. Validation backend du schéma et des droits.
3. Action enregistrée et autorisée, éventuellement confirmée.
4. Envoi au client via un canal authentifié.
5. Exécution par le routeur de l’application.
6. Accusé client et état exécuté/échoué.
7. Réponse factuelle de l’assistant.

Une navigation explicitement demandée peut être autorisée directement selon politique. Une écriture métier suit son propre endpoint et les approbations requises ; elle n’est pas une mutation cachée dans une navigation.

## Exemple conceptuel

```json
{
  "schema_version": "1",
  "action_id": "action-demo-024",
  "conversation_id": "conversation-demo",
  "type": "navigate",
  "route_id": "repair_detail",
  "params": {"repair_id": "R-024"}
}
```

Identifiants illustratifs. Le backend remplit les identifiants, l’expiration, la décision d’autorisation et l’acteur à partir de la session. Le modèle ne fournit pas des rôles fiables.

## Droits et ergonomie

Vérification de l’objet avant ouverture ; route inaccessible refusée. Préserver les modifications non sauvegardées et demander une décision avant de quitter un formulaire modifié. Afficher l’action et permettre son annulation tant qu’elle n’est pas exécutée.

Les boutons de confirmation n’exécutent que l’action validée côté serveur et liée à l’acteur, à la version, au hash du contenu et à l’expiration. Le frontend ne peut pas transformer un analyst en acheteur.

