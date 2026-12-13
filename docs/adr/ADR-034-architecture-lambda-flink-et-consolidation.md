# ADR-034 — Architecture Lambda, job Flink des alertes et contrat de consolidation

Statut : acceptée, 2026-12-10 ; amendée le 2026-12-11. **Réalisé et vérifié pour la règle de stock bas** : mode shadow, puis **bascule de propriété vers Flink effectuée** (propriétaire explicite, accord mesuré, retour arrière immédiat). Les trois autres règles restent propriété de Spark, sans moteur Flink éligible (voir « Propriétaire explicite de chaque règle »).

## Contexte
ReLoop produisait ses alertes avec Spark Structured Streaming (ADR-007). Deux besoins sont apparus : (1) un moteur de flux à faible latence pour les règles à état par clé (alerte de stock), (2) une manière **prouvable** de comparer deux moteurs et de passer de l'un à l'autre sans double écriture. Les décisions précédentes (ADR-007) écartaient Flink « hors périmètre du cours » ; ce choix est révisé pour la règle de stock bas uniquement.

## Lambda ou Kappa ?
| | Lambda (retenu) | Kappa |
|---|---|---|
| Idée | une couche **batch** (vérité, historique complet) + une couche **rapide** (faible latence) + une couche de **service** | un seul moteur de flux, l'historique se rejoue depuis le journal |
| Pour ReLoop | **la couche batch existe déjà** (zone `curated` Delta, dédoublonnée, historique complet depuis septembre) ; Kafka ne conserve que 7 jours (rétention par défaut) | exigerait une rétention Kafka illimitée **et** de rejouer des mois d'événements déjà supprimés : impossible pour l'historique antérieur à la rétention |
| Coût | deux chemins de calcul à maintenir, d'où un **contrat de consolidation** explicite (ci-dessous) | un seul chemin |

Raison déterminante, **mesurée** : un premier essai de Flink lisant Kafka depuis le début a calculé un stock faux pour les références ayant des mouvements plus anciens que la rétention : 3 228 alertes actives chez Spark, datées de septembre à novembre, étaient absentes chez Flink, et seules 1 734 clés concordaient (contre 4 972 une fois l'instantané utilisé). Kafka avait déjà supprimé les ~6 500 premiers événements de chaque partition. Sans la couche batch, le moteur rapide est **silencieusement faux**.

## Trois rôles du batch (à ne pas confondre)
| Rôle | Quoi | Outil | Quand | Qui fait foi |
|---|---|---|---|---|
| **1. Bootstrap historique** | niveau de départ de chaque (référence, entrepôt) jusqu'aux offsets de coupure Kafka, pour qu'un moteur rapide démarre juste | `spark-snapshot` → `stock_snapshot*` | avant un **démarrage à froid** de Flink, après perte de son état | `curated` à une version enregistrée |
| **2. Recalcul batch** | recalcul complet d'un résultat depuis `curated` (commandes par jour, rapport hebdomadaire et ses révisions) | `spark-batch`, job du rapport (ADR-035) | à la demande / chaque lundi | le batch |
| **3. Consolidation des vues provisoires** | ce que la couche rapide a écrit (fenêtres de ventes, `stock_levels`, alertes) est confronté au recalcul complet ; écarts chiffrés, expliqués ou corrigés | `spark-batch` (`CONSOLIDATE_APPLY=true` corrige : insertion et mise à jour seulement, jamais de suppression) | à la demande | le batch |

**Absence de double comptage — ce qui est démontré** (tests/integration/data/test_lambda_consolidation.py, test_flink_alerts.py) :
- *frontière batch/rapide* : le résultat de Flink (instantané + Kafka depuis la coupure) égale un recalcul indépendant sur **toutes** les clés (5 267 alertes actives, sévérités comprises) ; un événement n'est lu qu'une fois, par l'instantané (offset < coupure) **ou** par Flink (offset ≥ coupure) ;
- *événement rejoué* : un événement publié deux fois avec le même `event_id` est compté une fois (curated, niveau, alerte, incident) ;
- *vue provisoire = recalcul complet* : `stock_levels` égale, **clé par clé** (16 498 clés), la somme recalculée de zéro depuis tout `curated` ; `spark-batch` le contrôle et le rapporte (`stock_missing`, `stock_extra`, `stock_different`) ;
- *écart réel trouvé et résorbé* : une mesure de débit avait supprimé 10 000 lignes de `stock_levels` alors que `curated` gardait leurs événements ; la consolidation les a détectées (10 000 manquantes, 0 en trop, 0 différente) et corrigées (`CONSOLIDATE_APPLY=true`), second rapport : 0 écart.

**Correction tardive — ce qui est démontré** :
- *stock* : un mouvement daté de 5 jours arrivé maintenant modifie le niveau (le stock est une somme : l'ordre d'arrivée compte, pas la date), résout l'alerte, ne fait pas reculer la date du dernier événement et n'ouvre aucun nouvel incident ;
- *rapport hebdomadaire de bout en bout* (jeu de données isolé, vrai job Spark, vrais exports, serveur de capture) : un paiement daté de la semaine publiée mais arrivé après donne la **révision 2** avec le détail du changement (`gross_paid_cents` 8 000 → 12 500), exports relus, **un seul** e-mail de correction ; une troisième exécution est `UNCHANGED` et n'envoie rien ;
- *fenêtres de ventes du streaming* : le watermark écarte les événements très tardifs ; `spark-batch` les compte et prouve que l'écart s'explique **entièrement** par eux (`unexplained_by_lateness = 0`).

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
- Table `alert_rule_engines` : pour chaque type d'alerte, **un seul** moteur propriétaire (`SPARK` ou `FLINK`). Le moteur propriétaire écrit dans `alerts` (donc incidents, e-mails, écran) ; l'autre écrit dans `alerts_shadow` **sans aucun effet visible** (depuis V10, `alerts_shadow` garde en plus la trace du moteur propriétaire : voir l'amendement du 2026-12-13).
- Les moteurs ne décident pas : ils appellent tous deux `write_alert('<moteur>', …)` et **la base route**. Un moteur ne peut ni se déclarer propriétaire ni modifier la table : `analytics_writer` n'a pas ce droit (testé).
- **Mode shadow** : un moteur nouveau tourne en parallèle du propriétaire, ses écritures vont dans `alerts_shadow`, la vue `alert_engine_comparison` (accord, désaccord d'état ou de sévérité, clés vues par un seul moteur) mesure l'écart. Il sert aussi de **réchauffement** : un démarrage à froid se fait en shadow (voir la reprise ci-dessous).

### Propriétaire explicite de chaque règle (migration V8)
Table `alert_rule_ownership`, en lecture seule pour les moteurs : pour chaque règle, l'**équipe responsable**, les **moteurs éligibles** (ceux qui la produisent réellement), le **moteur de repli** et la décision (qui, pourquoi).

| Règle | Équipe responsable | Moteurs éligibles | Repli | Propriétaire actuel |
|---|---|---|---|---|
| `LOW_STOCK` | logistique | Spark, Flink | Spark | **Flink** (bascule du 2026-12-11) |
| `WAREHOUSE_SATURATION` | logistique | Spark | Spark | Spark (ADR-036) |
| `PAYMENT_FAILURE` | administration | Spark | Spark | Spark (fenêtre d'une minute, pas d'implémentation Flink) |
| `ORDER_SPIKE` | ventes | Spark | Spark | Spark (fenêtre d'une minute, pas d'implémentation Flink) |

`set_alert_rule_engine(type, moteur, acteur, motif)` (propriétaire du schéma seulement) **refuse** : un acteur ou un motif vide ; une règle **sans propriétaire explicite** ; un moteur **non éligible** ; une bascule vers un moteur autre que le repli quand **plus de 0,1 %** des clés sont en désaccord entre les deux moteurs. Le **retour au moteur de repli n'est jamais bloqué** (retour arrière d'urgence). Chaque bascule est historisée (`alert_rule_engine_changes`). Testé, dont la bascule refusée en désaccord (transaction annulée) : tests/integration/data/test_rule_ownership.py.

### Bascule de `LOW_STOCK` vers Flink (effectuée)
Conditions réunies avant la bascule : propriétaire explicite et Flink éligible ; **accord 5 350 clés sur 5 350** entre les deux moteurs ; résultat égal au recalcul indépendant ; reprise après perte du TaskManager **et** du JobManager testée ; supervision technique de Flink en place (ADR-037). Un premier essai de bascule a été **refusé par la garde** : 91 clés sur 5 349 (1,7 %) étaient vues par Flink seulement. Cause : des nettoyages de tests avaient supprimé leurs lignes d'alerte côté Spark alors que Flink, qui recalcule depuis les événements, les voyait encore en stock bas. Elles ont été réconciliées par des réceptions synthétiques sur ces clés (voie normale), puis la bascule a été acceptée.

Effet : les incidents de stock bas sont désormais ouverts par Flink (`engine = FLINK`) ; Spark continue d'écrire en shadow. **Retour arrière** (une commande, sans redéploiement) : `SET search_path = analytics; SELECT set_alert_rule_engine('LOW_STOCK','SPARK','<acteur>','<motif>')`. Après une bascule, la vue de comparaison ne se remplit qu'au fil des nouveaux événements (l'état historique est dans `alerts`).

### Trace complète de chaque moteur (migration V10, amendement du 2026-12-13)
**Défaut mesuré.** Jusqu'à V9, le propriétaire n'écrivait que dans `alerts` : sa copie dans `alerts_shadow` ne vieillissait pas seulement, elle n'était plus mise à jour du tout tant qu'il était propriétaire. Après un retour d'urgence vers Spark (toujours permis), le retour vers Flink était refusé par le garde d'accord (99,9 %) alors que les deux moteurs s'accordaient : le garde mesurait la **péremption de la copie**, pas un désaccord. Mesuré sur la pile le 2026-12-13, sans aucun redémarrage : 22 clés sur 5 753 en « désaccord » (17 alertes créées pendant la propriété de Flink, absentes de sa copie, et 5 états ou sévérités périmés) ; 243 sur 5 717 après une passe complète de tests qui crée des alertes de stock bas. Un démarrage à froid « réparait » l'écart parce qu'il réécrivait toute la copie shadow, sans traiter la cause : l'écart revenait à chaque nouvelle alerte créée sous la propriété de Flink.

**Correction.** `write_alert` trace maintenant l'écriture de **chaque** moteur dans `alerts_shadow`, propriétaire ou non ; le propriétaire écrit en plus `alerts`. Inchangé : un seul moteur écrit `alerts` (un seul incident, un seul e-mail), valeur de retour `OWNER`/`SHADOW`, vue `alert_engine_comparison` (elle lit la trace du moteur **non** propriétaire), garde d'accord, retour au moteur de repli jamais bloqué. La migration rattrape la trace du propriétaire actuel depuis `alerts`. Preuves : base jetable (`tests/integration/db/test_fresh_and_existing_database_migrations.py`) : avant V10 le retour est refusé, après V10 il est accepté, un vrai désaccord (clé vue par un seul moteur) bloque toujours la bascule vers Flink ; pile réelle : retour d'urgence puis retour vers Flink dans une transaction annulée, refusé avant (22/5 753), accepté après (5 753/5 753 `MATCH`).

**Limite assumée.** Juste après un retour d'urgence vers Spark, le garde compare `alerts` à la trace de Flink : il détecte une trace incomplète, pas ce que Spark aurait produit seul sur les clés qu'il n'a pas retraitées depuis (il ne se remplit qu'au fil de ses nouveaux événements). La décision d'exploitation de revenir à Flink reste donc humaine et motivée ; le garde ne la remplace pas.

## Sémantiques
- **Temps** : temps événementiel (`occurred_at`) pour la date de l'alerte ; la règle de stock n'a pas de fenêtre, donc aucun watermark.
- **Doublons** : Flink dédoublonne **par clé** (état gardé 24 h) ; Spark dédoublonne **globalement** par `event_id` (illimité). Les deux sont corrects pour de vrais doublons (même clé). Ils divergent seulement si deux références différentes reçoivent le même `event_id` : le cas a été observé (voir Limites).
- **Garanties** : lecture Kafka au moins une fois ; points de contrôle Flink toutes les 10 s (état et offsets ensemble) ; écriture idempotente côté base ⇒ effet observable « exactly-once » sans transaction distribuée (même raisonnement que ADR-007).
- **Reprise** : perte d'un TaskManager = reprise au dernier point de contrôle (testée). **Perte du JobManager** (testée par un vrai `docker kill`) : Docker ne relance pas un conteneur tué à la main ; l'exploitant (ou l'orchestrateur) le redémarre, et `start-job.sh` **reprend depuis le dernier point de contrôle complet** retenu dans le volume (état et offsets Kafka ensemble). Avant ce correctif, le JobManager redémarré **rejouait l'historique depuis l'instantané** : le résultat final était le même, mais Flink réémettait d'anciennes transitions (alerte ouverte puis résolue) et, propriétaire de la règle, créait **134 incidents et 276 notifications en double** (mesuré). Après le correctif : aucun incident, événement ni notification de plus, résultat identique, un événement nouveau traité normalement (tests/integration/data/test_flink_resilience.py).
- **Démarrage à froid** (volume de points de contrôle perdu, `FLINK_RESTORE=false`, nouvel instantané à appliquer) : il **rejoue l'historique** et réémettrait d'anciennes transitions. Procédure : (1) repasser `LOW_STOCK` à Spark (retour au repli, toujours permis), (2) republier l'instantané si besoin (`spark-snapshot`), (3) démarrer Flink à froid et le laisser rejouer en shadow, (4) vérifier l'accord (`alert_engine_comparison`), (5) rebasculer avec acteur et motif. **Limite résiduelle** : après une reprise normale, les transitions des quelques secondes précédant la panne (fenêtre d'un point de contrôle, 10 s) peuvent être réécrites ; l'écriture est idempotente pour un état inchangé, mais une alerte ouverte puis résolue dans cette fenêtre pourrait rouvrir un incident.

## Limites et résultats mesurés (honnêteté)
- **Stock bas uniquement sur Flink** : `PAYMENT_FAILURE` et `ORDER_SPIKE` (fenêtres d'une minute) et `WAREHOUSE_SATURATION` (désormais produite par Spark, ADR-036) ne sont pas portées sur Flink ; `alert_rule_ownership` empêche d'en désigner Flink propriétaire.
- **Accord Flink / règle appliquée au stock de Spark** : 4 993 des 4 994 clés en alerte, 0 faux positif, mêmes sévérités. La clé restante (`998061:1`) est expliquée : le générateur de test réutilise le même `event_id` pour deux références, Spark (déduplication globale) a écarté le second, Kafka et `raw` le contiennent ; Flink reflète Kafka. C'est un défaut des **données synthétiques**, non corrigé ici (les tests de chaos comptent des quantités exactes).
- **Égalité avec un recalcul indépendant** (Python, depuis l'instantané et Kafka) : testée sur toutes les clés, avec les sévérités.
- **Le dédoublonnage de Flink est borné à 24 h** ; un doublon dont l'original date de plus de 24 h ne serait pas reconnu (c'est précisément ce que la réconciliation batch détecte).
- **Rétention Kafka** : si l'instantané est plus vieux que la rétention (7 jours par défaut), le job échoue au démarrage : il faut le republier. Aucune alerte automatique ne republie l'instantané aujourd'hui.
- **Échelle** : le démarrage lit toutes les clés de l'instantané (quelques milliers aujourd'hui) ; au-delà de quelques centaines de milliers de clés, il faudrait une source par lots.
- **Ressources** : limites de mémoire configurées de 1,1 Go (JobManager) et 1,7 Go (TaskManager), consommation réelle non mesurée. **Flink propriétaire de `LOW_STOCK` suppose le profil `flink` démarré** : sans lui, Spark écrit en shadow et aucune alerte de stock bas n'est ouverte (la règle technique « job Flink arrêté », ADR-037, ne se déclenche que si un job a tourné dans les 2 dernières heures). Commande de démarrage complète dans le runbook.
- **Points de contrôle** dans un volume local, pas dans MinIO (le greffon S3 de Flink est disponible dans l'image mais n'est pas activé).
