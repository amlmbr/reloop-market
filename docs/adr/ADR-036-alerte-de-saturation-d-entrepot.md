# ADR-036 — Alerte de saturation d'entrepôt (strictement au-dessus de 90 %)

Statut : acceptée, 2026-12-11. **Réalisé et vérifié** sur la pile réelle (stock-service → Kafka → Spark → PostgreSQL → centre d'alertes → serveur de capture).

## Contexte
Le type d'alerte `WAREHOUSE_SATURATION` existait dans le centre d'alertes (ADR-033) mais **aucun producteur** ne l'alimentait : la capacité d'un entrepôt n'était pas dans les événements de stock. Le domaine de stock a déjà sa propre règle (vue `inventory.warehouse_occupancy`) : un entrepôt est en `SATURATION_PROCHE` quand `occupé × 100 > capacité × 90`.

## Décision
1. **Règle unique, en entiers** : saturé ⇔ `unités × 100 > capacité × 90`. Aucun flottant : 90 % pile (900 sur 1 000) n'est **pas** une saturation, 901 sur 1 000 en est une. La même formule est écrite à trois endroits qui doivent concorder : la vue du domaine, la fonction pure `saturation.is_saturated` (Spark) et la colonne `warehouse_status.saturated` calculée par la base (`GENERATED ALWAYS`).
2. **Le fait vient du propriétaire des données.** Le stock-service ajoute à chaque événement `stock.movement` la capacité de l'entrepôt et ses unités occupées **après** le mouvement, dans la même transaction que le mouvement (outbox, ADR-006). Aucun autre service ne recalcule l'occupation.
3. **Dernier état connu, monotone.** Spark retient, par entrepôt, le mouvement le plus récent du micro-lot portant ces champs et l'enregistre dans `analytics.warehouse_status` avec `WHERE event_at <= EXCLUDED.event_at` : un événement plus ancien arrivé après un plus récent n'écrase rien. Les anciens événements (sans capacité) ne créent ni ne résolvent aucune alerte.
4. **Alerte** : `WAREHOUSE_SATURATION:<entrepôt>`, sévérité `WARNING` dès qu'on dépasse 90 %, `CRITICAL` à l'entrepôt plein (occupé ≥ capacité). Elle passe par `write_alert('SPARK', …)` : propriétaire explicite Spark (ADR-034, amendement), incident, notification aux abonnés de l'équipe logistique, rattaché à l'entrepôt. Elle se résout quand on repasse à 90 % ou moins ; une réapparition ouvre un **nouvel** incident.
5. **Droits** : l'administration et la logistique traitent l'incident (accusé de réception, assignation) ; l'analyse lit sans agir ; ventes, catalogue, clients et livreurs n'y accèdent pas (contrôle côté serveur, testé).

## Vérifié (tests/integration/data/test_warehouse_saturation.py)
- 89,9 % puis **90,0 % exactement** : aucune alerte, aucun incident ; 90,1 % : alerte `WARNING`, incident ouvert par Spark, e-mail reçu par le serveur de capture (« Saturation d'entrepôt », référence `ALERT-<id>`) ;
- dépassement jusqu'à l'entrepôt plein : sévérité `CRITICAL` sur le **même** incident (historique `OPENED`, `SEVERITY_CHANGED`) ;
- événement dupliqué (même `event_id`) : aucun nouvel incident ; retour à 90 % : résolution, historique conservé, e-mail de résolution ;
- événement plus ancien arrivé après : l'état retenu ne bouge pas ; réapparition : nouvel incident ;
- droits par rôle (403/404 selon le cas, accusé de réception par la logistique, dérogation réservée à l'administration) ;
- anciens événements sans capacité : aucun état d'entrepôt, aucune alerte ;
- **chemin réel** : une réception passée par l'API de stock (entrepôt de Lille) donne un état égal, valeur pour valeur, à la vue `warehouse_occupancy` du domaine, avec le même verdict.

## Limites
- Les entrepôts réels ne peuvent pas atteindre **exactement** 90 % (Lille : 586 unités de capacité, 527,4 à 90 %) : la borne exacte est donc prouvée sur des entrepôts **synthétiques** (numéros ≥ 9 000 000, nettoyés en fin de test), jamais sur un vrai entrepôt.
- Lille (93,3 %) est réellement au-dessus du seuil dans les données de démonstration : l'alerte correspondante est réelle et reste active.
- Seul Spark produit cette règle (pas d'implémentation Flink) : `alert_rule_ownership` interdit toute bascule vers Flink.
- Un entrepôt sans aucun mouvement depuis le déploiement n'a pas d'état : il n'alerte qu'à son prochain mouvement (le domaine reste la référence de l'occupation).
