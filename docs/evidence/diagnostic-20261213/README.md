# Diagnostic du 13 décembre 2026 : 503 de repairs-service, divergences Flink/Spark, panne et reprise

Rapport demandé avant toute publication. Il distingue ce qui est **vérifié**, **partiel** et **non vérifié**.
Les journaux bruts cités sont dans ce dossier. Rien n'a été publié : la copie de publication n'est pas poussée.

## 1. Résumé

| Sujet | Statut | Une phrase |
|---|---|---|
| 503 de repairs-service (`GET /v1/recommendations/basket`) | **ANOMALIE NON RÉSOLUE** | Cause du délai non établie. Non reproduit. Des journaux ont été ajoutés pour la prochaine occurrence. Aucun délai ni nouvel essai n'a été modifié. |
| Divergences Flink/Spark | **Mécanisme reproduit et corrigé** (migration V10) | Les clés de l'incident initial n'ont **pas** été conservées : le mécanisme a été reproduit, pas l'incident lui-même. |
| Test de panne et de reprise | **Cause établie** | Une veille du poste (9 h 53), pas un défaut du produit. Les quatre phases sont mesurées séparément. |
| Attente `wait_until` | **Vérifié** | Limite explicite conservée ; un service réellement bloqué échoue toujours au délai demandé. |

Les passes vertes ci-dessous **ne résolvent pas** le 503 : il ne s'est simplement pas reproduit pendant elles.

## 2. Le 503 de repairs-service : anomalie non résolue

### Ce qui a été observé
Deux réponses 503 « inventaire injoignable ou trop lent (plus de 2 s) » le 2026-12-12 :

| Heure (UTC) | Identifiant de corrélation | Trace | Durée passerelle |
|---|---|---|---|
| 22:04:28 | `2a84b9ab5c35d55f9c46a09bc5ba7c82` | `1c3d38b84f30433f5916becc2bc25a09` | 2,031 s |
| 22:18:25 | `cbbd4a119d360fcaec3e1a568c6b3cf3` | `8422e0325768cae9828710f498717023` | 2,041 s |

Sur 151 appels de recommandation vus dans les journaux de la passerelle, ce sont les deux seuls au-dessus d'une seconde.

### Ce qui est établi
- Les deux échecs sont le **premier appel** `BatchGetAvailability` après un redémarrage de stock-service par les tests (redémarrages à 22:00:00, 22:06:12, 22:07:13, 22:11:03…).
- Stock-service était en marche (disponibilité 270 s, collecte Prometheus en 10 à 30 ms, pause de ramasse-miettes maximale 0,01 s, CPU 0,3).
- Les compteurs de stock-service n'enregistrent **aucun appel** pour ces deux requêtes : l'appel n'a pas abouti côté serveur, ou n'y est pas arrivé.
- Avec stock-service arrêté, l'appel échoue à 2,0 s exactement, canal à l'état `CONNECTING` : la signature correspond.
- Tempo ne contient que les spans de la passerelle ; repairs-service n'était pas tracé et son identifiant de corrélation était régénéré à chaque appel gRPC. La corrélation entre les trois services était donc **impossible** à l'époque.

### Ce qui n'a pas pu être reproduit
Environ 15 redémarrages ou arrêts/démarrages de stock-service : premier appel en 0,64 à 0,94 s par la passerelle (0,35 à 0,40 s en gRPC direct à froid, 0,02 s à chaud). Attentes à l'arrêt de 20, 120, 270 et 280 s : 0,74 / 0,725 / 0,267 s. Processeur saturé à ×1 et ×2 des 16 cœurs : 0,73 à 0,81 s. Durée côté serveur gRPC au maximum 0,14 à 0,22 s. Le script de sonde est conservé : `sonde_premier_appel_inventaire.py`.

### Hypothèses non démontrées
Reconnexion ou canal à moitié ouvert après le redémarrage ; JVM froide sous charge ; pics de processeur de Spark/MinIO toutes les ~10 s (la surveillance des paniers lit `curated`, non partitionné ; la première évaluation a pris 12,11 s à froid).

### Ce qui a été fait (instrumentation seulement)
- repairs-service : l'identifiant de corrélation de la requête est propagé aux appels gRPC (`correlation.py`, middleware, `inventory_grpc.py`) ; journaux `inventory_grpc_failed` (code, durée, état du canal, identifiant) et `inventory_grpc_slow` (> 1 s). Vérifié en direct avec stock-service arrêté : `DEADLINE_EXCEEDED après 2.00 s (canal CONNECTING)`, identifiant retrouvé.
- stock-service : journal WARN de tout appel gRPC non OK ou ≥ 1 s, et de tout appel annulé par le client (méthode, durée, identifiant).
- surveillance des paniers : journal des évaluations lentes (`CART_SLOW_SECONDS`, 5 s par défaut).
- **Aucun délai, aucun nouvel essai, aucune limite n'a été modifié.** Le délai de 2 s reste la règle.

### À faire à la prochaine occurrence
Relever dans l'ordre : le journal `inventory_grpc_failed` de repairs-service (durée et état du canal), le journal gRPC de stock-service au même identifiant, puis la trace Tempo.

## 3. Divergences Flink/Spark

### Les chiffres 239 et 243
Le journal brut de la première passe (`panier-abandonne-20261212`, `passe-1-data-3-echecs.log`) dit : **« 243 clés sur 5717 en désaccord (seuil 0,1 %) »**. Le garde-fou compte toutes les clés qui ne sont pas `MATCH`.
Le chiffre « 239 » est apparu dans un tableau de synthèse et dans un message de suivi **sans source conservée** : il n'est pas reproductible. **243 fait foi.** Le tableau d'évidence du panier abandonné a été corrigé.

### Cause (mécanisme reproduit)
Avant la migration V10, le moteur propriétaire n'écrivait que dans `alerts` ; sa copie dans `alerts_shadow` restait ancienne ou absente pour les clés créées ou modifiées pendant sa propriété. Après un retour d'urgence vers Spark puis vers Flink (ce que fait le test `set_owner`), la comparaison voyait des désaccords alors que les moteurs étaient d'accord, et le garde-fou refusait la bascule.

Reproduit le 2026-12-13 **sans aucun redémarrage**, dans une transaction annulée : 22 clés sur 5 753 en désaccord (17 `ONLY_OWNER` : alertes d'essai créées sous la propriété de Flink ; 3 `DIFFERENT_STATE` ; 2 `DIFFERENT_SEVERITY`), bascule refusée (« 22 clés sur 5753 »). Après V10 : 5 753 clés sur 5 753 `MATCH`, aller-retour accepté (transaction annulée, propriétaire resté FLINK).

### Ce qui n'a pas été conservé
**Les clés exactes de l'incident initial (les 243) n'ont pas été conservées** : le démarrage à froid de Flink et la remise en état ont eu lieu avant la capture. Je n'affirme donc pas que les 22 clés reproduites sont les 243 d'origine. Je dis seulement que le **mécanisme** (copie fantôme du propriétaire non tenue à jour) est reproduit, qu'il explique des désaccords du même type, et qu'il est corrigé.
Les restaurations manuelles de l'historique (`alert_rule_engine_changes`, ids 23, 26, 33, 40, « résidus d'essais ») vont dans le même sens.

### Retard temporaire ou incohérence persistante
Persistante : l'écart ne se résorbait pas avec le temps, car la copie du propriétaire n'était jamais réécrite. Un démarrage à froid ne fait que réécrire la copie ; il n'est donc **pas** un correctif et il n'a pas été utilisé comme tel.

### Correction
Migration V10 (`write_alert` écrit toujours la trace du moteur appelant ; rattrapage de l'existant). Les tests de migration montrent : refus avant V10, accord après, **et un vrai désaccord (clé de Spark inconnue de Flink) continue de bloquer la bascule**. Amendement dans l'ADR-034 et le runbook `flink-alertes.md` (nouvelle ligne de dépannage : conserver la liste des clés avant tout démarrage à froid).

Limite : juste après un retour d'urgence, le garde-fou compare `alerts` à la trace de Flink ; il détecte une trace incomplète, pas ce que Spark aurait produit.

## 4. Test de panne et de reprise : mesures et veille du poste

### Preuve de veille du poste (première défaillance)
Journal Windows (heure locale UTC+1) : veille le 13/12 à 01:10:07, sortie à 11:03:37, soit 9 h 53 ; sauts d'horloge à 19:44 et 23:15:49 ; trou de 588,8 min dans Prometheus (00:15:00Z → 10:03:50Z) ; `up{service="payment-service"}` = 0 à 00:09:20Z (le test l'avait arrêté) et resté à 0 jusqu'au `finally` du test à ~10:04. Le service n'était pas en panne : le poste dormait.

### Phases mesurées séparément (`scripts/measure_service_outage.py`, 3 essais, sans veille : écart horloge murale − horloge monotone = 0)

| Phase | Mesure | Détail |
|---|---|---|
| Arrêt (`docker stop`) | ≈ 1,0 s | |
| Détection Prometheus (`up` = 0) | 14,9 / 13,7 / 15,0 s | intervalle de collecte 10 s |
| Alerte Grafana `reloop-service-down` | inactive 15,4 s → en attente 20,5 s → déclenchée 50,4 s après l'arrêt (48,6 et 49,9 sur les autres essais) | évaluation 10 s, `for: 30s` |
| Service prêt après démarrage | 8,1 / 8,1 / 9,8 s | |
| Prometheus `up` = 1 après démarrage | 17,3 / 17,3 / 16,6 s | |
| Alerte résolue après démarrage | 30,0 / 29,9 / 29,3 s | |
| Total | ≈ 80 s | |

### Délais attendus et marges
Le délai de déclenchement se justifie : 10 s de collecte + 10 s d'évaluation + 30 s de `for:` = 50 s. Les budgets du test (60 s, 120 s, 120 s, 120 s) laissent une marge de 2 à 4 fois. Les contrôles métier du test sont conservés.

### Interruptions des passes data du 13 au 15 décembre : causes et mesures

Une passe data complète dure 1 h 05. Trois passes successives ont été invalidées par le poste, pas par le produit.

| Passe (révision) | Ce qui s'est passé | Preuve | Résultat |
|---|---|---|---|
| 68a0254, début 13/12 14:38Z | Veille de 9 h 52 (13/12 16:38:55 → 14/12 02:31:16, heure locale), 3 s après un débranchement du chargeur, motif Windows 0 « bouton ou capot » | Kernel-Power 42 et 107, événement 105 | 108 réussis, 2 échecs (voir ci-dessous) |
| 3ddacd3, début 14/12 01:35Z | Arrêt brutal du poste (Kernel-Power 41, code d'arrêt 0, aucun appui sur le bouton, dernière trace 03:21:15) ; redémarrage à 09:32 | événements 41 et 6008 | **Aucun résultat de passe** : 88 tests exécutés, 2 échecs sans détail conservé (les tests de saturation d'entrepôt n° 87 et 88) |
| 2e932b3, début 14/12 23:41Z | Veille de 10 h 32 (15/12 00:48:02 → 11:20:33), chargeur branché, motif 0 | événements 42 et 107 | 111 réussis, 2 échecs (voir ci-dessous) |

Un deuxième arrêt brutal a eu lieu le 14/12 (dernière trace 14:28:08, redémarrage à 23:46), hors passe. **La cause des deux arrêts brutaux n'est pas établie** : pas de code d'arrêt, pas de fichier de vidage, pas de bouton. Je n'affirme ni coupure d'alimentation ni blocage.

**Pourquoi le maintien éveillé n'a pas suffi.** Le plan d'alimentation actif avait « mettre en veille » pour la fermeture du capot, le bouton d'alimentation et le bouton de veille, sur secteur comme sur batterie (valeur 1 pour les trois). Le maintien éveillé de l'application ne bloque que la veille d'inactivité (déjà réglée sur « jamais »). Un capot fermé ou un appui sur un bouton met le poste en veille quand même. Je ne peux pas dire lequel des deux s'est produit.

**Mesure prise (avec l'accord explicite de l'utilisateur).** Capot, bouton d'alimentation et bouton de veille réglés sur « ne rien faire », **sur secteur seulement**, le temps de la passe maîtrisée et des scénarios navigateur. Valeurs initiales conservées dans `reglages-alimentation-valeurs-initiales.json` et dans un marqueur de restauration ; restauration à la fin, ou tout de suite en cas d'échec ; après un arrêt brutal, le marqueur dit si elle reste à faire. Suivi du chargeur toutes les 30 s (journal `suivi-poste.log` conservé dans la source, **non publié** : il décrit les heures de fonctionnement du poste). **Réglages restaurés** (1, 1, 1) le 15/12 après les scénarios navigateur ; aucune restauration en attente.

**Passe maîtrisée.** 2eb6999, 15/12 12:58Z → 14:04Z : 132 relevés du poste, aucun trou de plus de 90 s, chargeur branché de bout en bout, aucune veille détectée, aucun jeton redemandé.

### Les échecs de ces passes

| Test | Passe | Constat | Statut |
|---|---|---|---|
| `test_flink_resilience` (reprise du JobManager) | 68a0254 | Après le rejeu, +2 incidents, +2 incidents ouverts, +2 événements. Ce sont deux incidents « panier abandonné » de Spark (13408 et 13409, ouverts à 15:00:28Z), dont les paniers dataient de 14:30:18Z, c'est-à-dire de ma passe interrompue : le délai de 30 min est arrivé à échéance pendant le test. Le résultat de Flink était identique à l'avant-panne. | **Cause établie** : compteurs trop larges. Test corrigé (3ddacd3) : les compteurs portent sur la règle de Flink (stock bas) ; un doublon de Flink reste détecté. |
| `test_a_real_export_failure…` (rapport hebdomadaire) | 68a0254 | `KeyError: 'items'` à la première lecture après la veille de 9 h 52 ; le statut HTTP et la réponse n'ont **pas** été capturés. | **Cause non établie.** Le test vérifie maintenant le statut avant de lire `items` et journalise sinon requête, statut, durée restante du jeton et réponse, sans jeton (2e932b3). |
| tests de saturation d'entrepôt n° 87 et 88 | 3ddacd3 | Échecs sans détail conservé (arrêt brutal). Rejoués seuls après redémarrage : 13 réussis (avec les tests de `wait_until` et de statut HTTP). Réussis dans la passe maîtrisée. | **Cause inconnue.** Un ciblé vert ne prouve rien sur l'échec d'origine. |
| `test_the_whole_life_of_a_cart_alert` | 2e932b3 | **401** à 10:21:28Z, une minute après le réveil ; le test avait obtenu son jeton avant la veille. Ni l'en-tête ni le corps ne sont capturés. | Expiration **probable, non prouvée directement** (voir « Le 401 »). Réussi dans la passe maîtrisée. |
| `test_one_public_order_is_traceable…` (passerelle) | 2e932b3 | La commande 165 est restée `PAYMENT_PENDING` : orders-service signale à 10:38:40Z une erreur d'entrée-sortie (`I/O error on POST … null`) vers payment-service, qui n'a reçu aucune requête à cet instant. Une seule occurrence de cette erreur dans la fenêtre 10:20 → 10:40. | **Cause de l'erreur réseau non établie.** Réconciliation vérifiée (ci-dessous). Réussi dans la passe maîtrisée. |

**Réconciliation de la commande 165 : un état cohérent, sans double effet.** La commande et son paiement ont été purgés par le nettoyage du test ; l'état final ne se relit donc plus dans la base. Le lac de données (`curated`) conserve les événements de la corrélation `chain-1c224a465b` : un `order.created` (10:38:40Z), une `reservation.created`, un `stock.movement`, **un seul** `payment.succeeded` (10:38:45Z, cinq secondes après l'erreur), aucun doublon, aucun relâchement de réservation. C'est le comportement prévu (« paiement INCONNU, réconciliation planifiée », rejeu idempotent).

### Le 401 : reproduction et preuve historique, deux choses distinctes

- **Reproduction provoquée (15/12, 12:41Z)** : jeton de 900 s ; appel avant expiration : HTTP 200 ; appel 45 s après l'expiration : **HTTP 401**, `Bearer error="invalid_token"`, corps « jeton invalide ou expiré ». Cela prouve qu'un jeton expiré reçoit ce refus. Journal : `expiration-jeton-401.log`.
- **Preuve historique (incident du 15/12, 10:21:28Z)** : seul le statut 401 est capturé. L'âge du jeton n'a pas été relevé. L'expiration est la cause la plus probable (jeton de 900 s, veille de 10 h 32), mais ce n'est pas démontré directement. Pour le rapport hebdomadaire du 13/12, même le statut manque : cause non établie.
- **Correction (2eb6999)** : les jetons des tests data sont redemandés *avant usage* quand leur date d'expiration est passée, et le test le signale. La décision ne vient que de cette date : un 401 ou un 403 reçu reste un échec, aucun jeton n'est renouvelé après un refus. Durées de vie des jetons du produit et tests d'expiration inchangés. Six tests purs couvrent `read_json` et ce comportement.

## 5. `wait_until` : limite explicite, service bloqué non masqué

`tests/integration/data/conftest.py` :
- le délai demandé (`timeout`) est compté **hors veille** ; avec un poste éveillé, un service réellement bloqué échoue au bout de `timeout`, sans aucun crédit ;
- une veille est reconnue seulement si `time.sleep(interval)` dépasse de plus de 30 s ; elle est alors ajoutée au délai ;
- le crédit total de veille est **plafonné à 14 h** par attente (`MAX_SUSPENSION_CREDIT`) : il n'y a pas d'attente infinie ;
- le message d'échec indique « hors veille du poste N s » ; chaque détection imprime une ligne.

`tests/integration/data/test_wait_until.py` (6 tests, horloge simulée, **6 réussis**) : délai strict ; veille non comptée ; une veille ne cache pas une condition toujours fausse ; un contrôle lent n'est pas une veille ; crédit plafonné ; service bloqué sans veille = aucun crédit.

## 6. Résultats réels des suites

Révisions de la branche `structure-backend-frontend-android` : `3b97c25` (départ), `a2b230d`, `68a0254`, `3ddacd3`, `2e932b3`, `2eb6999` (dernière à ce jour) ; le commit du présent rapport suit.

| Suite | Révision exécutée | Résultat | Remarque |
|---|---|---|---|
| Hook de commit (statique, unitaires, contrats) | 2eb6999 | 13/13 étapes réussies | secrets 1 457 fichiers ; catalogue 83, insights 44, auth 9, gateway-auth 23, repairs 107, pipeline 29, Airflow 55, assistant 336, JavaScript 24, contrats 53 |
| db (`tests/integration/db`) | a2b230d | **151 réussis** | passe complète du dossier |
| services (`tests/integration/services`) | a2b230d | **522 réussis, 10 ignorés** | les 10 ignorés : faux serveur Stripe absent |
| repairs (`tests/integration/repairs`) | a2b230d | **81 réussis** | passe complète du dossier ; **le 503 ne s'est pas reproduit, il n'est pas résolu** |
| data (`tests/integration/data`), passe maîtrisée | 2eb6999 | **116 réussis, 0 échec, 0 ignoré** en 1 h 05 min 08 s | passe complète, sans veille (voir ci-dessus) |
| Navigateur, ciblé : client (activité du panier ×3, offres ×2) | 2eb6999 | **5 réussis** | scénarios ciblés, **pas la suite navigateur complète** |
| Navigateur, ciblé : back-office (alertes ×5, rapport hebdomadaire ×6) | 2eb6999 | **11 réussis** | scénarios ciblés, **pas la suite navigateur complète** |
| JUnit stock-service | a2b230d | 10 réussis | |

**Ce qui n'est pas une passe complète.** Les 13 tests ciblés après redémarrage et les scénarios navigateur sont des relances ciblées. Les passes data de 68a0254 (2 échecs), 3ddacd3 (interrompue) et 2e932b3 (2 échecs) sont **invalidées** par les interruptions décrites plus haut ; leurs journaux sont conservés (`passe-data-*.log`).

**Écart entre révisions.** Les passes db, services et repairs ont tourné sur a2b230d. Les cinq commits suivants ne modifient que des fichiers de `tests/integration/data` (vérifié par `git diff --name-only a2b230d HEAD`) : le code du produit et les suites db, services et repairs sont inchangés. Les images Docker en marche ont été construites à partir de a2b230d.

**Navigateur.** Les bundles web (`Frontend/apps/*/dist`, 12/12) précèdent 3b97c25, mais aucun fichier source du dossier `Frontend` n'a changé depuis 3b97c25 ; seul `api.d.ts`, régénéré par le hook, est plus récent et sa version suivie par Git est identique.

**Non exécuté.** Suite navigateur complète ; comparaison de performances par `EXPLAIN` ; relances db/services/repairs sur 2eb6999 (inutiles : aucun code produit ni test de ces dossiers n'a changé).


## 7. Copie de publication

Copie : `C:\efrei\Data use case\reloop-market-publication`, branche `main`, dépôt distant `origin/main` = `8a1eaa2`. **Rien n'a été poussé, aucune publication.**

### Commits appliqués (identité de l'utilisateur, aucune mention d'outil)

| Source | Publication | Contenu |
|---|---|---|
| `3b97c25` | `a5a5749` (déjà là) | alerte « panier abandonné » |
| `a2b230d` | `efcd818` | migration V10, traçabilité gRPC, attente insensible à la veille |
| `68a0254` | `6b4a48d` | deux limites explicites de `wait_until` |
| `3ddacd3` | `184f555` | compteurs du rejeu Flink limités à sa règle |
| `2e932b3` | `851de71` | statut HTTP vérifié avant la lecture du rapport hebdomadaire |
| `2eb6999` | `d1dbb26` | jetons de test redemandés avant usage |

La copie a donc 6 commits d'avance sur `origin/main` (`a5a5749` et les cinq ci-dessus), appliqués avec `git format-patch` puis `git am --3way` sans conflit. Le commit du présent rapport est appliqué ensuite ; ses SHA sont donnés dans le message de livraison.

### Comparaison des fichiers à `2eb6999` (source) et `d1dbb26` (publication), par empreinte de contenu

| | Source | Publication |
|---|---|---|
| Fichiers suivis | 1 856 | 1 854 |
| **Identiques** | 1 847 | 1 847 |

Les 1 847 identiques sont les 1 840 d'avant plus les 7 fichiers nouveaux de ces commits (migration V10 et sa révision, `correlation.py`, `measure_service_outage.py`, `http_checks.py`, `test_http_checks.py`, `test_wait_until.py`). **Tous les fichiers applicatifs sont identiques.** Les écarts sont les mêmes que pour `3b97c25` / `a5a5749` et sont volontaires :

- **Source seulement (5)** : les fichiers de configuration locale de l'outil de travail (consignes et méthode de design), exclus de la publication par `.gitignore`.
- **Publication seulement (3)** : `docs/design/README.md`, `docs/design/direction-artistique.md`, `docs/design/recette-visuelle.md`, copies neutres des références du skill (les deux dernières sont identiques en contenu à celles du skill).
- **Contenu différent (4)** : `.gitignore` (ajoute les fichiers de configuration locale de l'outil, `*.log`, clés et `.env.*` sauf l'exemple), `AGENTS.md`, `README.md` (section « Environnement et conventions techniques », références d'outil retirées), `docs/design/reloop-art-direction.md`.

`docs/progress.md` n'est pas dans cette liste : il est identique dans les deux copies.

### Contrôle des secrets, fichiers et historique à publier

Fait sur la copie de publication, pour les 6 commits d'avance (messages et diffs complets : 694 000 caractères) et sur l'arbre suivi (19,9 millions de caractères).

- **Valeurs du `.env` source** : 29 valeurs secrètes recherchées (noms contenant PASSWORD, SECRET, _KEY ou TOKEN, 12 caractères ou plus, absentes de `.env.example`) ; **aucune trouvée** dans l'historique ni dans l'arbre. Les valeurs ne sont jamais affichées.
- **Motifs génériques** (clé privée, AWS, GitHub, Slack, Stripe live, affectation littérale) : 0 occurrence hors valeurs publiques. Un jeton JWT est repéré dans `scripts/demo_access.py` : c'est un jeton de démonstration **non signé** (`alg: none`), déjà publié, sans changement.
- **Fichiers interdits suivis** (`.env`, configuration locale de l'outil, clés, certificats) : aucun. Seuls des fichiers `.log` sont suivis, malgré la règle `*.log` du `.gitignore` de la publication : trois journaux de `docs/evidence/panier-abandonne-20261212/` (déjà dans `a5a5749`, non publiés) et, avec le commit du rapport, les journaux de ce dossier. Ils ne contiennent ni jeton (le seul jeton tronqué d'un ancien journal a été masqué) ni valeur du `.env`. `suivi-poste.log` n'est pas publié : il décrit les heures de fonctionnement du poste, il est retiré de cette copie et de ses commits non publiés (la source le garde).
- **Mentions d'outil** : 0 dans les messages et dans les lignes ajoutées ; les mentions présentes dans l'arbre (README, `.gitignore`, deux documents) sont déjà dans `origin/main` et n'ont pas changé.
- **Auteur** : tous les commits portent l'identité de l'utilisateur, sans ligne `Co-Authored-By`.

Le contrôle est refait après l'application du commit de ce rapport (message de livraison).

## 8. Limites restantes

- Le 503 reste non résolu (section 2).
- Les clés de l'incident initial des divergences n'existent plus (section 3).
- Un démarrage à froid de Flink n'est pas validé comme correctif.
- Les scénarios de panne dépendent d'un poste éveillé : une veille reste possible (fermeture du capot, batterie), même avec le maintien éveillé demandé à l'application.
- La cause de l'erreur réseau orders-service → payment-service du 15/12 n'est pas établie (réconciliation correcte).
- La cause des deux arrêts brutaux du poste (14/12) est inconnue.
- La cause du `KeyError: 'items'` du rapport hebdomadaire du 13/12 reste non établie (statut non capturé) ; la preuve du 401 du 15/12 est une inférence, la reproduction est distincte.
- Seules des relances ciblées ont couvert la navigation : suite navigateur complète non rejouée ; db, services et repairs non rejoués sur `2eb6999` (code produit inchangé depuis `a2b230d`).
- Pas de comparaison de performances par `EXPLAIN` dans ce chantier.
- Azure reste NOT_CONFIGURED ; paiements en mode test uniquement ; e-mails capturés par Mailpit seulement.
