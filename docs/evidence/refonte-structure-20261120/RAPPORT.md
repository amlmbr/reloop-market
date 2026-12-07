# Rapport de refonte : structure des services, inventaire et conformité Bloc 1 (2026-11-20)

> **Code examiné** : dépôt `reloop-market` à l'état du 2026-11-20, **après** la refonte. **Référence « avant »** : le code du 2026-11-13 (paquets `fr.efrei.reloop`, services Python à plat), mesuré le même jour sur la même pile (`01-baseline-avant-integration-services.txt`). Une sauvegarde des sources avant refonte existe hors dépôt : `reloop-market-AVANT-refonte-packages.zip` (sans `.env`, `node_modules`, `.venv`, `target`).
> Ce rapport suit le plan de la demande : documents lus, inventaire, structure, vérifications, limites. Les statuts : **vérifié** (commande exécutée, résultat conservé), **écrit non exécuté**, **non implémenté**, **bloqué**.

## 1. Documents lus
| Document demandé | Lu | Remarque |
|---|---|---|
| `Projet_final_Market (1).docx` | oui (copie identique à `Projet_final_Market.docx`) | volets 1 à 4, ADR, RBAC (5 rôles), livrables : dossier 15–25 pages, soutenance 20–30 min |
| `Market (1)(3).pptx` | **absent sous ce nom** ; lu : `Market (1).pptx` et `Market.pptx` (contenus identiques) | 14 diapositives : architecture, Saga, contrats communs, outils par langage |
| `Market_decoupage_microservices.pptx` | oui, diapositives 4 à 7 (texte et notes) ; **les images des diapositives (arborescences) n'ont pas été examinées visuellement** : les listes de dossiers du texte et des notes ont servi (controller/service/repository/dto ; routers/schemas/services/clients/repositories/models) | |
| `Fiche épreuve Bloc 1 - EC1.pdf` | oui | 40 % dossier écrit, 60 % jury ; 30 min = 10 présentation + 15 échange + 5 délibération ; collectif individualisé |
| `RNCP40875 - Grilles dévaluation Bloc 1.pdf` | oui | niveaux 0, 2, 3, 5 ; total « sur 20 » |
| `market-dashboard-reactif.zip` | oui (un fichier HTML de 31 Ko) | constantes JavaScript et minuterie simulent les données ; sert de référence d'écrans (5 onglets + matrice des droits + utilisateurs). La recette de ReLoop lit les API, bases et Kafka réels. |
| Dépôt de référence Java `amlmbr/GestionSurveillance` | oui, le 2026-11-20 par l'API publique GitHub (arbre récursif + `Backend/pom.xml`) | `Backend/src/main/java/com/example/jeeproject/` : `ai`, `controllers` (12), `dto` (5), `entity` (10), `repo` (10), `sec` (config + sous-paquets `controller`, `entity`, `filters`, `repo`, `services`), `services` (interfaces + `…Impl`), `JeeprojectApplication` à la racine ; `Backend/` contient `pom.xml`, `mvnw`, `mvnw.cmd`, `.mvn/wrapper` ; Spring Boot 3.4.0, Java 21, JPA, MySQL, Spring AI 1.0.0-M4 ; **aucun `src/test`** |
| Consignes du dépôt, README, contrats, ADR, matrice, preuves | oui | |

## 2. Livrables et où les trouver
| Livrable demandé | Où |
|---|---|
| Arborescence avant/après et fichiers déplacés | [structure-des-dossiers.md](../../architecture/structure-des-dossiers.md) |
| Tableau des technologies réellement détectées | [inventaire-technologies.md](../../architecture/inventaire-technologies.md) |
| Nom exact de la Gateway, son rôle et ses preuves | idem + [gateway.md](../../architecture/gateway.md) + `11-gateway-jar.txt` |
| Moteur GraphQL, imports, schéma, route | idem (tableau « Catalogue GraphQL ») |
| Correspondance des packages du cours et du dépôt Java | [structure-des-dossiers.md](../../architecture/structure-des-dossiers.md) §2 et §3 |
| Services Java et Python réorganisés | `Backend/services/*`, `Backend/innovations/*` ; garde `tests/contract/test_layering.py` |
| Dictionnaire des données et domaines propriétaires | [data-dictionary.md](../../architecture/data-dictionary.md) (régénéré le 2026-11-20 : **identique**, aucun schéma modifié) + §4 de la structure |
| Contrats et documentation | `Backend/contracts/` (+ `proto/` proposé), [roadmap-extensions.md](../../architecture/roadmap-extensions.md), [authentication.md](../../architecture/authentication.md) (comptes techniques) |
| Matrice RNCP et liens vers les preuves | [rncp-matrix.md](../../rncp-matrix.md) |
| Fiches des innovations | `docs/innovations/A1-…` à `A10-…` (carte de repérage ajoutée à chacune) |
| README de lancement et parcours de démonstration de 10 minutes | `README.md`, [demo-10-minutes.md](../../soutenance/demo-10-minutes.md) |

## 3. Commandes exécutées et résultats (code final du 2026-11-20)
| Niveau | Commande | Résultat | Preuve |
|---|---|---|---|
| Avant refonte (référence) | `pytest tests/integration/services` | **234/234** (12 min 50) | `01-baseline-avant-integration-services.txt` |
| Après refonte Java seule | idem | **234/234** (10 min 34) | `02-java-integration-services-apres.txt` |
| static, unit, java, contract | `python scripts/run_tests.py --level static,unit,java,contract` | **10/10 étapes** : unitaires 299 (catalogue 29, insights 17, réparations 79, assistant 165, JavaScript 9), JUnit 18, contrat 24 (dont 18 de garde d'architecture), secrets, en-têtes, TypeScript | `03-niveaux-rapides.txt`, `10-java-junit.txt` |
| Recette A1–A10 + transversal | `scripts/acceptance_innovations.py` | **230/230** en deux temps (voir le fichier) | `04-recette-A1-A10.txt`, `docs/evidence/innovations-acceptance/` |
| Intégration auth, réparations, services (Python restructuré) | `pytest tests/integration/{auth,repairs,services}` | 76 + 52 + 234 = **362/362** | `07-integration-auth-repairs-services-apres-python.txt` |
| Intégration complet (code final) | `python scripts/run_tests.py --level integration` | **533/534** ; échec : `test_access_token_actually_expires` (horloge : la VM Docker avance de 4 s sur l'hôte) | `06-integration-complet-final.txt` |
| Données (Kafka, Spark, Delta, insights, observabilité) | `python scripts/run_tests.py --level data` | **31/31** en deux temps (un test corrigé : isolation du lac) | `08-data.txt` |
| Navigateur | `python scripts/run_tests.py --level e2e` | **141/141** en deux temps (un test sensible à l'heure rejoué seul) | `09-e2e.txt` |
| Gateway et versions | archive du conteneur ; `pip list` | Spring Cloud Gateway Server WebMVC 5.0.2 ; Strawberry 0.339.1 | `11-…`, `12-…` |
| Assistant | `GET /v1/assistant/status` | Azure `NOT_CONFIGURED` ; local `READY` (llama3.2) | `13-assistant-status.txt` |
| Dictionnaire des données | `scripts/gen_data_dictionary.py` | identique à la version versionnée | — |

## 4. Écarts, corrections et limites
**Corrigé pendant la refonte**
- Le build Java échouait derrière Avast (TLS intercepté) : prise en charge facultative de `Backend/services/corporate-ca.pem`.
- `test_real_order_flows_through_the_whole_chain_once` prenait un ancien événement du lac portant le même `order_id` (numéros réutilisés après une remise à zéro de la base) : le test ne retient plus que les événements postérieurs à la commande. Ce n'est pas une régression du code.
- Le scanner de secrets a signalé une variable de test nommée `secret` : renommée.

**Nouvelle fonctionnalité signalée** : le journal d'audit des refus 403 nomme l'identité, les rôles, la méthode et le chemin (jamais le jeton). Prouvé par `ProblemAuthHandlersTest` et par le niveau intégration (534 tests).

**Non exécuté, absent ou partiel**
- gRPC `BatchGetAvailability` : **absent** (contrat proposé). MCP : **absent**. Azure/Foundry : **jamais exécuté**.
- Pseudonymisation des emails : remplacée par la minimisation à la source (aucun e-mail dans le lac) ; accès restreint à `raw` : politique écrite, non testée par un refus.
- Haute disponibilité : une instance de chaque service ; limitation d'appels non distribuée.
- CI GitHub : écrite et adaptée (tests JUnit), **jamais exécutée**.
- Démarrage depuis une machine vierge : non exécuté (la pile a été relancée depuis des images existantes ; les images Java ont été reconstruites).
- Mesure de compaction Delta : chiffres du 2026-11-07 conservés ; seul le test de budget de latence a été rejoué (réussi).
- Dossier technique `.docx` et diaporama non régénérés.
- Horloge Windows en retard de 4 s sur la VM Docker : fait échouer des tests sensibles à l'heure ; correctif `w32tm /resync` en administrateur (non fait ici).

**Points à préciser auprès du certificateur** : voir la fin de [rncp-matrix.md](../../rncp-matrix.md).
