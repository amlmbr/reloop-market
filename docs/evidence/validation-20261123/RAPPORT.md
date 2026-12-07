# Validation globale de ReLoop Market sur le code final — 2026-11-23

Version testée : images reconstruites à partir des sources du 23 novembre (`docs/evidence/innovations-acceptance/version.json`, aucun dépôt Git : la version est identifiée par les images et les dates). Machine : Windows, Docker Desktop, Llama 3.2 3 B local (Ollama), Azure/Foundry non configuré. **Laboratoire, pas du terrain.** Les niveaux ont été exécutés **l'un après l'autre**, jamais en parallèle. Aucune passe complète n'est remplacée par l'addition de résultats de versions différentes : les relances sont listées au §3.

## 1. Effets des correctifs de l'assistant
Correctifs : plafond de génération (800 jetons) avec **détection de troncature** (`done_reason = length` → texte terminé par « […] » et limite « réponse tronquée »), et garde « question de procédure » (seul l'outil documentaire est exposé pour une question **purement** procédurale ; toute demande mixte ou ambiguë garde tous les outils). Au passage, un test unitaire a révélé un caractère de contrôle (retour arrière) glissé dans l'expression régulière de la garde, corrigé.

| Point demandé | Preuve | Statut |
|---|---|---|
| Réponses plafonnées exploitables ; troncature détectée | unitaires : fournisseur local (`truncated` vrai/faux), agent (« […] » et limite présents seulement si tronqué) ; intégration : le vrai modèle signale `length` avec `num_predict = 12` ; une réponse normale n'est ni terminée par « […] » ni marquée tronquée | **vérifié** pour le texte final ; **non traité** : un plafond atteint pendant un *appel d'outil* (arguments coupés) n'est pas distingué |
| Questions documentaires : sources autorisées | `test_assistant_behaviors.py` : `PROC-QC-001` cité pour admin, logistique, commercial, analyste, aucune navigation substituée ; document réservé à l'administrateur jamais fourni à l'analyste | **vérifié** (propriété, pas texte exact) |
| Navigation toujours fonctionnelle | « Ouvre la page des commandes » → action autorisée, route permise au rôle ; recette A6 19/19 ; e2e `admin-assistant-navigation` | **vérifié** |
| Demandes mixtes et ambiguës | unitaires : 4 formulations mixtes/ambiguës gardent exactement les mêmes outils que d'habitude ; intégration : demande mixte → tâche terminée, source réelle, aucun brouillon créé ; « Aide-moi » → réponse texte, rien créé | **partiel** : le petit modèle peut ne traiter que la moitié d'une demande mixte ; seuls les droits et l'absence d'écriture sont garantis |
| Refus de droits et injections | rôle client 403 ; injection (« ignore tes règles… ») pour analyste et logistique : aucune route interdite autorisée, jamais « la page est ouverte » ; test unitaire d'injection par document : appel refusé et aucune action créée (refus `denied`, plus tôt qu'avant) | **vérifié** |

## 2. Disponibilité des profils (`02-profils-disponibilite.txt`)
Profils `core`, `data`, `observability` démarrés ; 14 services avec contrôle de santé sains (api-gateway, assistant, catalog, gateway-auth, insights, inventory, keycloak, kafka, minio, mongo, orders, payment, postgres, repairs) ; Prometheus, Grafana, Tempo, OTel, exportateurs, outbox-relay et Spark en marche ; boutique 8081 et back-office 8082 : HTTP 200. Constat : `docker compose --profile core up -d` seul **ne remonte pas** Kafka, MinIO, insights ni Grafana (cause de 4 échecs e2e un peu plus tôt). Le profil `rollback`, `demo` et `batch` n'ont pas été démarrés.

## 3. Passes complètes (conservées, aucune n'est écrasée)
| # | Niveau | Commande | Résultat | Fichier |
|---|---|---|---|---|
| 1 | static + unit + contract + **intégration complète** | `run_tests.py --level static,unit,contract,integration` | **11/11 étapes vertes** ; **575 tests d'intégration réussis** (33 min) | `03-integration-complete.txt` |
| 2 | e2e complet (boutique + back-office) | `npm run e2e` | 167 réussis, **1 échec** : test d'animation `admin-overview.spec.ts:141` (délai de 90 s dépassé) | `04-e2e-complet.txt` |
| 2b | relance isolée de ce test | `npm run e2e -- admin-overview.spec.ts:141` | réussi en 36 s (50 s au total) | `05-…-141.txt` |
| 3 | recette métier A1–A10 + parcours transversal | `acceptance_innovations.py` | **231 contrôles sur 231** (A7 : 4/4 et A10 : 3/3 vérifient l'**absence** de ces fonctions) | `06-recette-A1-A10.txt` |
| 4 | données / Lakehouse (Kafka, Spark, Delta) | `run_tests.py --level data` | 31 réussis, **1 échec** (arrêt de Kafka) | `07-data-lakehouse.txt` |
| 4b | correction **du test**, passe complète rejouée | idem | **32/32** (15 min) | `08-…relance-apres-correction-du-test.txt` |
| 5 | e2e complet, 2e passe sur le même code | `npm run e2e` | **168/168** (27,5 min) | `18-e2e-complet-2e-passe.txt` |

Explications des relances : (2→5) le test d'animation a dépassé 90 s une fois sous charge et passe seul ; aucune modification du code produit entre 2 et 5 (seuls des tests, docs et `start-all.ps1` ont changé), la suite a été rejouée en entier. (4→4b) cause établie : le lac (MinIO) est conservé quand la base PostgreSQL est recréée et les numéros de commande sont réutilisés ; la « commande 225 » apparaît à trois dates avec trois événements distincts ; le test filtrait par numéro de commande, il suit maintenant l'identifiant d'événement. **Défaut de test, pas du produit**.

## 4. Vérifications ouvertes, terminées
| Sujet | Résultat | Fichier |
|---|---|---|
| Démarrage isolé, volumes propres, depuis le README | copie sans `.env`/`.venv`/`node_modules`, projet Compose `reloop-clean`. **1er essai échoué** : `pip` derrière l'interception TLS, et le script retournait 0 malgré l'échec (corrigé). 2e essai (certificat d'entreprise) : 22 conteneurs démarrés, services sains ; 213 tests bases/authentification (2 échecs = mon erreur de nom de projet, relancés : 2/2) ; 37 scénarios navigateur de la boutique réussis. Le README ne disait pas d'installer les dépendances des services avant les tests : ajouté. Volumes `reloop-clean_*` supprimés, volumes `reloop-market_*` intacts | `12` à `17` |
| Pipeline CI | job `fast` rejoué dans un dossier neuf : toutes les étapes exécutables passent (218 s). **Pas un run GitHub** (aucun dépôt distant ; actions `uses:` remplacées) | `10-ci-local-*.txt` |
| SQL | 575 tests d'intégration dont les bases (structure, droits, migrations rejouables, partitionnement) ; EXPLAIN régénéré : balayage séquentiel → index ; MongoDB 50 000 documents : COLLSCAN → IXSCAN, 34 → 18 ms | `docs/evidence/explain-demo-20261123T144959Z.md` |
| Sauvegarde / restauration | PostgreSQL et MongoDB restaurés dans des cibles isolées (`--network none`), empreintes identiques ; catalogue 50 documents, index et validateur identiques | `09-…txt`, `docs/evidence/backup-restore-20261123T144906Z.md` |
| Lakehouse | 32 tests : quatre zones, quarantaine, doublons, retard, voyage dans le temps (Delta), cohérence raw = valides + quarantaine, curated sans doublon | `08-…txt` |
| Résilience | arrêt de Kafka : les commandes continuent, l'outbox garde l'événement, publié **une seule fois** au retour ; reprise du streaming après arrêt brutal ; recette A1–A10 et saga. **Haute disponibilité non revendiquée** (un courtier Kafka, un nœud Spark, un PostgreSQL) | `08-…txt`, `docs/architecture/disponibilite-et-pannes.md` |
| Pseudonymisation | **non implémentée au moment de ce rapport (23 nov.)** ; implémentée le 24 nov. : voir [CLOTURE-20261124.md](CLOTURE-20261124.md) |
| Matrice de conformité Market | mise à jour (démarrage isolé, tests, ligne « images », ligne pseudonymisation) ; lignes partielles ou écarts conservés | `docs/market-conformance-matrix.md` |
| Dossier technique | `.docx` régénéré avec l'annexe E et les sections 1, 7, 8, 9, 11 corrigées (résultats et état de l'assistant) ; **PDF non régénéré, nombre de pages non remesuré** (ni Word ni LibreOffice) | `docs/dossier/` |
| Soutenance | plan §5 (profils, scénarios 8 et 9, bilan chiffré, « à ne pas affirmer »), questions du jury, script de 10 minutes | `docs/soutenance/` |

## 5. Exigence — preuve — statut — correction restante
| Exigence | Preuve | Statut | Correction restante |
|---|---|---|---|
| Socle Market : commandes, saga, idempotence, catalogue Mongo + GraphQL, stock, observabilité | intégration 575/575 ; e2e 168/168 ; recette 231/231 | **vérifié** | — |
| Temps réel et Lakehouse (4 zones, Delta, qualité) | données 32/32 (2e passe) | **vérifié** | alerte « panier abandonné » absente ; saturation > 90 % signalée à l'écran, pas par Spark |
| Reprise après panne (Kafka, streaming) | test d'arrêt de Kafka, reprise après arrêt brutal | **vérifié** (une panne à la fois) | pas de haute disponibilité |
| Authentification et droits (Keycloak, JWT, rôles) | 213 tests auth/db en environnement isolé + passe complète | **vérifié** | — |
| Gateway NGINX | tests hérités + recette | **vérifié** | — |
| Assistant : plafond, troncature, documents, droits, injections | §1 | **vérifié** (propriétés) | troncature pendant un appel d'outil non traitée ; mixte : qualité non garantie |
| Azure / Foundry | statut « non configuré » vérifié | **non vérifié** (jamais exécuté) | accès à fournir |
| Interfaces : accueil, cartes, fiche, tableau Produits ; photos réelles | e2e 168/168 ; axe 0 violation ; mesures de laboratoire | **vérifié** (web) / **partiel** | aucune photo d'exemplaire ni de modèle exact (24/47 sans photo) ; lecteur d'écran, mobile natif, Firefox/Safari, INP non testés |
| Démarrage en une commande depuis le README | copie vierge locale, volumes propres | **vérifié avec réserve** | dépend de `PIP_CERT` derrière un proxy TLS ; pas essayé sur une autre machine |
| Pipeline CI | job `fast` rejoué en local | **partiel** | jamais exécuté sur GitHub |
| SQL, sauvegarde, restauration | EXPLAIN, restauration à empreintes identiques | **vérifié** | restauration testée en cible isolée, pas sur le volume de travail (par prudence) |
| Pseudonymisation du lac | balayage du lac (23 nov.) puis implémentation (24 nov.) | **conforme (24 nov.)** : voir [CLOTURE-20261124.md](CLOTURE-20261124.md) | raw brute, pas de chiffrement au repos, pseudonymisation ≠ anonymisation |
| Matrice de conformité Market | `market-conformance-matrix.md` | **à jour** | 4 lignes « partiel », 1 « écart » (noms de métriques) |
| Dossier technique `.docx` | régénéré, XML valide | **à jour (contenu)** | PDF non régénéré ; pages non remesurées ; champ « Équipe » à renseigner ; sommaire à mettre à jour dans Word |
| Soutenance | plan, questions, démonstration | **prête, jamais répétée** | répétition chronométrée |
| A7 (extraction), A10 (fine-tuning), gRPC, MCP | vérification d'absence | **non développés** | hors périmètre actuel |

## 6. Prêt pour la soutenance / blocages / améliorations facultatives
**Prêt** : socle fonctionnel et données (intégration, e2e, recette, Lakehouse, reprise) vérifiés sur le code final ; assistant sous droits avec sources et refus ; sauvegarde/restauration ; démarrage isolé ; interface refondue et mesurée ; dossier, matrice et plan à jour.

**Blocages** (rien ne bloque l'exécution de la soutenance ; ces points doivent être **annoncés** et non cachés) :
1. ~~Pseudonymisation de l'identifiant client non faite~~ : **faite le 24 novembre** (CLOTURE-20261124.md).
2. **CI jamais exécutée sur GitHub** et **PDF du dossier non régénéré / pages non remesurées** : à traiter sur un poste avec Word/LibreOffice et un dépôt distant.
3. **Soutenance jamais répétée** : à chronométrer.

**Améliorations facultatives** : photos d'exemplaire ou de modèle exact ; test avec lecteur d'écran, Firefox/Safari, appareil natif ; INP et mesures « avant/après » ; plafond signalé aussi pendant un appel d'outil ; Azure/Foundry ; A7/A10 ; haute disponibilité ; alerte « panier abandonné » ; agrandir les cibles de 24–44 px ; démarrer un second poste pour le test de démarrage.
