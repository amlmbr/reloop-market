# A4 — Architecture de la V1 (contenu + règles)

**Décision** : pas de nouveau service. La V1 vit dans `repairs-service` (ADR : `docs/adr/ADR-011-assistant-et-recommandations.md`) car elle réutilise ses données (demandes, propositions acceptées), son accès au catalogue et à l'inventaire, et ses droits. Un `recommendation-service` séparé se justifierait avec la V2 (entraînement, magasin d'événements) — pas avant.

```
GET /v1/recommendations?context=repair|workshop|similar
        │ (passerelle : route /v1/recommendations → repairs-service ; jeton Keycloak validé)
        ▼
RepairService.recommendations()            ← entrées-sorties : catalogue (GraphQL), stock (inventory), PostgreSQL (historique, acceptations)
        │ pré-sélection catalogue (aucun appel réseau) → stock des seuls candidats (borne 40)
        ▼
product_recs.recommend()                    ← fonction PURE : éligibilité → score → diversité → raisons
```

## Pipeline de la fonction pure

1. **Éligibilité (éliminatoire, avant tout score)** : produit publié et actif ; compatible avec le modèle visé (sauf `similar`/catégorie seule) ; catégorie respectée ; un exemplaire contrôlé en stock ; prix ≤ budget. Chaque motif d'exclusion est compté (`excluded`).
2. **Score (0–1)** = compatibilité validée 0,50 ou documentée 0,25 + poids du modèle (récence/fréquence) ≤ 0,10 + catégorie 0,05 + grade (A 0,20, B 0,10) + budget 0,05 + popularité récente ≤ 0,15 (logarithmique, bornée). **Ce n'est pas une probabilité de compatibilité** ; la réponse le rappelle (`score_note`).
3. **Diversité** (rails atelier/similaires) : au plus 2 pièces d'une même catégorie dans le haut de liste.
4. **Raisons** : codes (`COMPATIBLE_VALIDATED`, `CATEGORY_MATCH`, `CERTIFIED_STOCK`, `GRADE_A`, `FROM_HISTORY`, `POPULAR_RECENT`…) + libellés français dérivés ; aucun texte généré par un modèle.

## Démarrage à froid

Sans historique, `workshop` ne devine rien : il répond `cold_start: true` avec un message demandant un modèle ou une catégorie. Avec un besoin explicite, les résultats sont étiquetés `EXPLICIT_NEED` et le score de contenu est réduit.

## Droits et confidentialité

Tout utilisateur authentifié peut appeler l'endpoint ; l'historique `workshop` n'est lu que pour **ses propres** demandes ; `repair_id` applique la même règle de visibilité que le détail d'un dossier (404 sinon). La popularité est un agrégat anonyme (acceptations des 180 derniers jours).

## Contrat et réutilisation par l'assistant

Réponse typée `PartRecommendations` (OpenAPI) : `product_id`, `score`, `reason_codes`, `reasons`, `model_version` (`rules-v1.0`), `generated_at`, `excluded`, `basis`. L'assistant peut expliquer un résultat à partir de ces codes ; il ne modifie jamais une compatibilité (A8 non plus).

## Cache et fraîcheur

Aucun cache : chaque appel relit catalogue et stock. Une recommandation affichée peut devenir périmée (stock réservé entre-temps) : la **réservation revérifie** l'exemplaire via l'inventaire (voir A1), la recommandation ne réserve rien.
