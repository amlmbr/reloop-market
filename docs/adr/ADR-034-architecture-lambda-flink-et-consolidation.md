# ADR-034 — Architecture Lambda, job Flink des alertes et contrat de consolidation

Statut : acceptée, 2026-12-10. **Réalisé et vérifié pour la règle de stock bas**, en mode shadow puis avec bascule de propriété. Les autres règles restent sur Spark (voir « Limites et résultats mesurés »).

## Contexte
ReLoop produisait ses alertes avec Spark Structured Streaming (ADR-007). Deux besoins sont apparus : (1) un moteur de flux à faible latence pour les règles à état par clé (alerte de stock), (2) une manière **prouvable** de comparer deux moteurs et de passer de l'un à l'autre sans double écriture. Les décisions précédentes (ADR-007) écartaient Flink « hors périmètre du cours » ; ce choix est révisé pour la règle de stock bas uniquement.

## Lambda ou Kappa ?
| | Lambda (retenu) | Kappa |
|---|---|---|
| Idée | une couche **batch** (vérité, historique complet) + une couche **rapide** (faible latence) + une couche de **service** | un seul moteur de flux, l'historique se rejoue depuis le journal |
| Pour ReLoop | **la couche batch existe déjà** (zone `curated` Delta, dédoublonnée, historique complet depuis septembre) ; Kafka ne conserve que 7 jours (rétention par défaut) | exigerait une rétention Kafka illimitée **et** de rejouer des mois d'événements déjà supprimés : impossible pour l'historique antérieur à la rétention |
| Coût | deux chemins de calcul à maintenir, d'où un **contrat de consolidation** explicite (ci-dessous) | un seul chemin |

Raison déterminante, **mesurée** : un premier essai de Flink lisant Kafka depuis le début a calculé un stock faux pour les références ayant des mouvements plus anciens que la rétention : 3 228 alertes actives chez Spark, datées de septembre à novembre, étaient absentes chez Flink, et seules 1 734 clés concordaient (contre 4 972 une fois l'instantané utilisé). Kafka avait déjà supprimé les ~6 500 premiers événements de chaque partition. Sans la couche batch, le moteur rapide est **silencieusement faux**.

## Architecture retenue
```
                    ┌──────────────── couche BATCH (vérité) ─────────────────┐
 Kafka ─► Spark ─►  raw ─► staging ─► curated (Delta, dédoublonné, historique complet)
   │                                         │
   │                                         ▼  job `spark-snapshot` (batch)
   │                              stock_snapshot + stock_snapshot_cut + stock_snapshot_meta   (PostgreSQL, remplacés dans une transaction)
   │                                         │ niveau de départ + offsets de coupure
   ▼                                         ▼
 couche RAPIDE :  Spark Structured Streaming (propriétaire actuel)    Flink (shadow ou propriétaire)
                              └──────────────► write_alert(moteur, …) ◄──────────────┘
                                                        │ routage PAR LA BASE selon alert_rule_engines
                                                        ▼
                                    alerts (propriétaire)  |  alerts_shadow (autre moteur)   ──► incidents, e-mails, écran (ADR-033)
```

## Contrat de consolidation (batch → rapide)
1. **Source de vérité** : `curated` (dédoublonnée par `event_id`, historique complet). Le batch ne lit qu'une **version** de `curated` ; elle est enregistrée (`curated_version`) : l'instantané est reproductible.
2. **Instantané** : pour chaque (référence, entrepôt), le niveau `on_hand` / `reserved` calculé sur les événements dont l'offset Kafka est **strictement inférieur** à une **coupure** par partition. La coupure est le **premier offset encore présent dans Kafka** au moment du calcul. Tables remplacées en bloc dans une seule transaction : un lecteur voit l'ancien instantané ou le nouveau, jamais un mélange.
3. **Garde batch** : si la zone `raw` n'a pas ingéré tout ce qui précède la coupure, aucun instantané n'est publié (code de sortie ≠ 0).
4. **Couche rapide** : Flink repart **exactement** des offsets de coupure (`OffsetResetStrategy.NONE` : si un offset a expiré, la lecture échoue au lieu de sauter des événements) ; à la première apparition d'une clé il charge son niveau de départ ; il ajoute ensuite chaque mouvement. Chaque clé de l'instantané passe aussi une fois dans la règle (mouvement de valeur nulle), même sans événement récent.
5. **Garde rapide** : sans instantané valide pour le topic, le job **refuse de démarrer** (pas de calcul silencieusement faux).
6. **Réconciliation** : le résultat de Flink est comparé à un recalcul indépendant et à Spark (voir les tests) ; tout écart est listé et expliqué. En cas de désaccord durable, **le batch fait foi** : on republie l'instantané et on relance le job.
7. **Idempotence** : toutes les écritures passent par `write_alert` (insertion ou mise à jour sur clé naturelle) ; rejouer un événement ne crée ni doublon d'alerte ni nouvel incident.

## Un moteur propriétaire par règle, mode shadow
- Table `alert_rule_engines` : pour chaque type d'alerte, **un seul** moteur propriétaire (`SPARK` ou `FLINK`). Le moteur propriétaire écrit dans `alerts` (donc incidents, e-mails, écran) ; l'autre écrit dans `alerts_shadow` **sans aucun effet visible**.
- Les moteurs ne décident pas : ils appellent tous deux `write_alert('<moteur>', …)` et **la base route**. Un moteur ne peut ni se déclarer propriétaire ni modifier la table : `analytics_writer` n'a pas ce droit (testé).
- Bascule : fonction `set_alert_rule_engine(type, moteur, acteur, motif)` — motif et acteur obligatoires, historique dans `alert_rule_engine_changes`, aucun redéploiement, aucune double écriture. Réservée au propriétaire du schéma.
- Vue `alert_engine_comparison` : accord, désaccord de sévérité ou d'état, clés vues par un seul moteur.
- État actuel : `LOW_STOCK` = Spark propriétaire, Flink en shadow. Aucune bascule définitive n'est faite : c'est une décision d'exploitation, pas une conséquence de ce changement.

## Sémantiques
- **Temps** : temps événementiel (`occurred_at`) pour la date de l'alerte ; la règle de stock n'a pas de fenêtre, donc aucun watermark.
- **Doublons** : Flink dédoublonne **par clé** (état gardé 24 h) ; Spark dédoublonne **globalement** par `event_id` (illimité). Les deux sont corrects pour de vrais doublons (même clé). Ils divergent seulement si deux références différentes reçoivent le même `event_id` : le cas a été observé (voir Limites).
- **Garanties** : lecture Kafka au moins une fois ; points de contrôle Flink toutes les 10 s (état et offsets ensemble) ; écriture idempotente côté base ⇒ effet observable « exactly-once » sans transaction distribuée (même raisonnement que ADR-007).
- **Reprise** : perte d'un TaskManager = reprise au dernier point de contrôle (testée). Perte du JobManager = redémarrage depuis les offsets de l'instantané (rejeu, résultat identique car écritures idempotentes) ; **limite** : l'état n'est pas conservé hors du conteneur (volume local, pas de haute disponibilité).

## Limites et résultats mesurés (honnêteté)
- **Stock bas uniquement** : `PAYMENT_FAILURE` et `ORDER_SPIKE` (fenêtres d'une minute) et `WAREHOUSE_SATURATION` (aucun producteur : la capacité d'entrepôt n'est pas dans les événements de stock) ne sont pas portées sur Flink.
- **Accord Flink / règle appliquée au stock de Spark** : 4 993 des 4 994 clés en alerte, 0 faux positif, mêmes sévérités. La clé restante (`998061:1`) est expliquée : le générateur de test réutilise le même `event_id` pour deux références, Spark (déduplication globale) a écarté le second, Kafka et `raw` le contiennent ; Flink reflète Kafka. C'est un défaut des **données synthétiques**, non corrigé ici (les tests de chaos comptent des quantités exactes).
- **Égalité avec un recalcul indépendant** (Python, depuis l'instantané et Kafka) : testée sur toutes les clés, avec les sévérités.
- **Le dédoublonnage de Flink est borné à 24 h** ; un doublon dont l'original date de plus de 24 h ne serait pas reconnu (c'est précisément ce que la réconciliation batch détecte).
- **Rétention Kafka** : si l'instantané est plus vieux que la rétention (7 jours par défaut), le job échoue au démarrage : il faut le republier. Aucune alerte automatique ne republie l'instantané aujourd'hui.
- **Échelle** : le démarrage lit toutes les clés de l'instantané (quelques milliers aujourd'hui) ; au-delà de quelques centaines de milliers de clés, il faudrait une source par lots.
- **Ressources** : limites de mémoire configurées de 1,1 Go (JobManager) et 1,7 Go (TaskManager), consommation réelle non mesurée ; le profil `flink` est **optionnel** et ne tourne pas par défaut.
- **Points de contrôle** dans un volume local, pas dans MinIO (le greffon S3 de Flink est disponible dans l'image mais n'est pas activé).
