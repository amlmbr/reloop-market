# Matrice exigences → implémentation → preuve → statut

Source des exigences : prompt `commun/PROMPT_SOURCE_01.md` et fiches A1–A10. « Preuve » = fichier ou test réellement exécuté. **Aucune ligne « vérifié » ne repose sur une simulation présentée comme réelle** : les simulations sont nommées.

## Assistant (A6) et secours local

| Exigence | Implémentation | Preuve | Statut |
|---|---|---|---|
| Azure Foundry en principe | `providers/foundry.py` (déploiement de modèle, function calling exécuté par le backend) | tests d'adaptateur à **transport simulé** : `tests/unit/test_providers.py` (23) | **implémenté, jamais exécuté contre Azure** |
| Agent Foundry publié / déploiement | `foundry/agent.definition.json`, `RUNBOOK_PUBLICATION.md`, `scripts/foundry_smoke.py` | smoke test sans configuration : code 2 `NOT_CONFIGURED`, aucun appel | **bloqué** (aucun accès Azure) |
| Secours local Llama | `providers/ollama.py`, routeur | tâches réelles sur `llama3.2:latest` (Ollama hôte) : `tests/integration/assistant` ; capacités testées par `probe` | **vérifié** |
| Conteneur → Ollama de l'hôte | `host.docker.internal:11434` | statut réel : `LOCAL_READY`, `tool_calling: true` | **vérifié** |
| État honnête des fournisseurs | `GET /v1/assistant/status`, badges d'interface | test d'intégration + e2e : Azure jamais « prêt » sans appel réussi (`UNVERIFIED` si seulement configuré) | **vérifié** |
| Pas de contournement sur 401/403/sécurité | `router.py` | `test_router.py`, `test_providers.py`, `test_tools_agent.py` (refus → pas d'appel local) | **vérifié** (unitaire) |
| Timeout / 429 Azure | `router.py` (retries, `Retry-After`, disjoncteur) | `test_router.py` (15) avec doubles ; **bascule « Azure injoignable » réelle** (point d'accès fermé) sur la pile : voir `A6-assistant-interne/evidence/` | **vérifié** (simulation d'indisponibilité, pas Azure) |
| Bascule en cours de tâche sans rejouer d'action | cache d'outils par tâche, clés d'idempotence, bascule persistante | `test_failover_mid_task_…` (un seul appel d'API, une seule action) | **vérifié** (unitaire) |
| Corpus local absent / sonde de récupération Azure | `docs.py` ; disjoncteur demi-ouvert | `test_an_empty_corpus_is_reported_as_unavailable` ; `test_router.py` | **vérifié** (unitaire) |
| Badge fournisseur / mode dégradé | `msg-provider`, `msg-degraded` | e2e `admin-assistant.spec.ts` (fournisseur) ; mode dégradé : réponse API | partiel : badge dégradé non couvert par e2e |
| Réponse = source documentaire (A6) | `search_authorized_documents` | intégration : `PROC-QC-001` cité, document admin jamais servi à un analyste | **vérifié** |
| Liste de commandes depuis l'API réelle | `list_orders` | intégration : `GET /v1/orders` en source ; arguments `status=PAYMENT_FAILED`, période Europe/Paris→UTC | **vérifié** |
| Demande ambiguë | consigne n° 7 du prompt système | `scripts/eval_assistant.py` (cas `ambiguous`) | mesuré, **non déterministe** (voir `A6_…/evaluation.md`) |
| Accès refusé respecté | jeton de l'utilisateur rejoué ; 404 objet | intégration (403 client, 404 tâche d'un autre) ; unitaire (`ToolDenied` rendu au modèle) | **vérifié** |
| Document malveillant ignoré | résultats d'outils « non fiables » ; route refusée par le serveur | `test_a_document_that_contains_a_fake_instruction…` (modèle scripté qui OBÉIT) | **vérifié** (unitaire ; pas avec un vrai modèle) |
| Action d'interface avec accusé | ledger `ui_actions`, `ack`, table de routes côté interface | intégration (autorisée → exécutée ; ack d'un autre utilisateur 404) ; `assistantActions.test.ts` (8) ; e2e | **vérifié** |
| Route non autorisée refusée | `ui_routes.validate` | `test_ui_routes_docs_proposals.py` (25) ; intégration | **vérifié** |
| Aucune écriture sans approbation | outils d'écriture limités au brouillon `DRAFT` ; approbation/exécution hors modèle | intégration A9 | **vérifié** |
| Mémoire préservée / sans répétition d'action | historique rejoué, cache par tâche | `test_the_local_model_receives_the_portable_history…` | **vérifié** (unitaire) |
| Mémoire : rétention, suppression, propriété | 30 jours, `DELETE`, 404 inter-utilisateurs | intégration (404) ; purge au démarrage observée dans les journaux | partiel : suppression non testée en intégration |
| Streaming | — | — | **non développé** (tâche interrogée) |

## Recommandations (A4), achats (A5/A9), prévision (A8)

| Exigence | Implémentation | Preuve | Statut |
|---|---|---|---|
| Éligibilité stricte, violation nulle | `part_recommendations.check_eligibility` | 200 besoins aléatoires → 0 violation ; intégration sur catalogue/stock réels | **vérifié** |
| Contrat `product_id, score, reason_codes, model_version, generated_at` | `GET /v1/recommendations` | tests d'intégration + OpenAPI | **vérifié** |
| Démarrage à froid | `workshop` sans historique | unitaire + intégration | **vérifié** |
| Baseline, découpage temporel, P@K/R@K/NDCG@K, couverture | `eval_recommendations.py` | `A4_…/evidence/eval_offline_synthetique.md` | **exécuté sur données SYNTHÉTIQUES** ; pas de performance réelle |
| « Souvent acheté avec » : modèle appris sur des paniers | `ml/train_basket_model.py`, `basket_model.py`, `GET /v1/recommendations/basket` | `test_basket_recommendations.py` ; ADR-026 (mesures) | **vérifié sur données SIMULÉES** ; à peine mieux qu'un comptage ; aucune performance réelle |
| Remise calculée par le serveur, dans le panier ou après achat | `orders-service` : migration V2, `OfferPricing`, `/v1/offers` | `OfferPricingTest.java` ; `test_offers.py` (devis, commande, paiement) | **vérifié** ; offres publiées à la main |
| V2 évaluée sur de vrais achats, événements de navigation | — | — | **non développé** |
| Dossier à deux références (A5) | `multipart.py` + `plan_purchases_multipart` + migration V2 + saisie + `?parts=multi` + interface | 8 + 11 tests unitaires ; 12 tests d'intégration (budget juste insuffisant → dossier non financé ; stock partiel → achat du seul manquant ; contrainte SQL) ; 2 e2e | **vérifié** ; limites : correspondance/réservation restent « une pièce » (les brouillons A9 reprennent désormais le plan multi, 2026-11-08) ; offres fournisseurs non branchées |
| Plan sous budget (A5) | `plan_purchases` | intégration `test_recommendations.py` | **vérifié** |
| Prévision, baseline, rétro-test (A8) | `build_forecast`, `backtest` | tests unitaires/intégration ; MAE | **vérifié** (WAPE/MASE non calculés) |
| États DRAFT…EXPIRED (A9) | `proposals.py`, `repository.py` | cycle réel : DRAFT→PENDING→APPROVED→EXECUTING→COMPLETED ; REJECTED | **vérifié** ; `EXPIRED` implémenté (évalué à la lecture) mais **non testé** ; `FAILED` jamais produit (exécution simulée) |
| Approbation liée à version + empreinte, créateur ≠ approbateur | contraintes SQL + API | intégration (409 empreinte périmée, 403 créateur/commercial) ; e2e navigateur | **vérifié** |
| Fournisseurs simulés | `supplier = 'SIMULATED'` (contrainte) | réponse d'exécution « SIMULÉE » ; aucun appel externe | **vérifié** |
| Extraction (A7), fine-tuning (A10) | — | — | **non développés** |

## Socle et transverses

| Exigence | Preuve | Statut |
|---|---|---|
| Keycloak conservé (jeton utilisateur, 401/403) | intégration assistant (anonyme 401, client 403) | **vérifié** |
| Design responsive conservé | e2e `admin-responsive.spec.ts` (pas de débordement 360–1024 px, navigation) | **vérifié** (voir journal e2e) |
| Aucun secret dans Git | `scripts/secret_scan.py` : OK | **vérifié** |
| Chaque fichier dit son rôle | `scripts/check_headers.py` : OK | **vérifié** |
| Pas d'opération Azure payante | aucune ressource créée | **respecté** |

## Correctifs du 2026-11-08 (A5 -> A9 -> A6)

| Exigence | Implémentation | Preuve | Statut |
|---|---|---|---|
| Le brouillon d'achat reprend les achats du plan multi (dossier, référence, quantité, coût) ; une pièce en stock reste identifiable sans devenir une ligne | `proposals.canonical_multi`, `POST /v1/assistant/proposals {parts}`, `coverage` / `already_covered`, garde `INCOMPLETE_COVERAGE` | 18 unitaires (`test_multipart_procurement.py`), 7 intégration pile réelle (`test_multipart_proposals.py`), reproduction avant/après (`a5-a9-link-*.json`) | **vérifié** ; mode `single` inchangé (contenu identique) |
| Le plan multi indique pour chaque pièce STOCK ou PURCHASE | `plan_purchases_multipart` (`coverage`, `from_stock`, `to_buy`) | 4 unitaires repairs, 1 intégration | **vérifié** |
| L'assistant voit pièce principale et complémentaires, distingue stock / achats / brouillon | `get_repair`, `get_purchase_plan` (multi par défaut), `get_repair_procurement` | unitaires + 3 intégration avec le vrai Llama (données d'outils), parcours transversal | **vérifié** ; texte du modèle de 3 B non déterministe (mots-clés seulement) |
| Vues filtrées : action structurée, filtres validés, droits avant, confirmation après | `app/intents.py`, `ui_routes`, `assistantActions.matchesLocation`, ack avec adresse constatée | 50 unitaires d'intentions (paramétrés), 8 intégration (5 explicites, ambigu, refusé, référence inconnue), 8 navigateur (URL, `aria-pressed`, requête API) | **vérifié** (Chromium/Windows) |

## RAG et fine-tuning (A6, A10)

| Exigence | Implémentation | Preuve | Statut |
|---|---|---|---|
| Recherche sémantique avec droits avant classement | `docs.py` (`retrieve`), `bge-m3` | `test_rag.py`, `ml/eval_rag.py` | **vérifié** (8 documents synthétiques) |
| Modèle de langage fine-tuné, comparé à une référence | `ml/train_lora.py`, `reloop-rag` | `ml/evaluate_llm.py` ; ADR-027 | **exécuté et mesuré** sur données synthétiques ; mesures automatiques |
| Réponse vérifiée avant affichage | `rag_answer.py` | `test_rag.py` | **vérifié** ; une phrase fausse sans nombre peut passer |

## Livraison, annulation, assistant client et orchestration (2026-12-09)

| Exigence | Implémentation | Preuve | Statut |
|---|---|---|---|
| Ticket de livraison émis au paiement, suivi daté | `orders-service` V3, `ShipmentTracking` | `ShipmentTrackingTest.java`, `test_delivery.py` | **vérifié** (transporteur simulé) |
| Annulation avec motif avant la prise en charge ; remboursement simulé, stock rendu | saga `CANCELLING`, `payment-service` V2 | `test_delivery.py`, `test_burst_services.py`, `customer-delivery.spec.ts` | **vérifié** ; course à la milliseconde documentée |
| Événements `order.cancelled`, `payment.refunded` | contrat, pipeline Spark | test de cohérence contrat/pipeline ; pipeline sur la pile (aucune mise en quarantaine) | **vérifié** ; remboursements non déduits des indicateurs de ventes |
| Chatbot : stock d'une pièce, commandes livrées/en cours, ticket, annulation (page ouverte), recommandations | `customer_agent.py`, `customer_tools.py` | `test_customer_commerce.py` (20), `test_customer_commerce_live.py` (4) | **vérifié** ; réponses par règles, sans modèle |
| Airflow : supervision de Kafka et Spark Streaming | `Backend/data/airflow` | 15 tests, exécutions sur la pile (`evidence/airflow-20261209.txt`) | **vérifié** en supervision ; **ne démarre pas** le streaming ; sans authentification |
