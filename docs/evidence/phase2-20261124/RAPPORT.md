# Rapport de clôture — phase 2 (assistants, rapports, réceptions, automatisations, routeur)

Date : 2026-11-25. État de départ restaurable : [00-etat-restaurable.md](00-etat-restaurable.md). Décisions : ADR-016 à ADR-019. Fiches : [docs/innovations/phase2](../../innovations/phase2/README.md).

## 1. Résultats d'exécution

Les chiffres du 2026-11-25 n'avaient pas été reportés ici. Ceux ci-dessous datent du **2026-12-07**, sur un code qui contient en plus les changements de ce jour-là (voir `docs/progress.md`).

| Contrôle | Résultat |
|---|---|
| Unitaires assistant-service (sans réseau ni modèle) | **307/307** (2026-12-07, `../tests-static+unit+contract+java+integration+data-20261207T154235Z.txt`) |
| Contrats OpenAPI / passerelle | **49/49** (2026-12-07, même fichier) |
| Intégration assistant (pile réelle + Llama local réel) | 94 tests (2026-12-07) : 3 échecs dans la passe complète, **réussis au rejeu** (`../tests-integration-rejeu-20261207.txt`) : 1 collision d'import du test, corrigée ; 2 dus au petit modèle local, qui n'avait pas appelé l'outil attendu (**comportement intermittent**) |
| Typage et tests front (admin / client) | typage sans erreur ; tests Node réussis, dont back-office 31/31 et client 16/16 (2026-12-07, fichier de la première ligne) |
| e2e navigateur (assistant client, assistant interne, rapports, réceptions) | **27/27** en deux temps (2026-12-07) : 26 dans la passe complète (`../tests-e2e-20261207T142111Z.txt`), le 27ᵉ (test périmé sur la fiche produit au téléphone) rejoué après correction avec son fichier |

Séparation **simulé / réel** : les fournisseurs Azure, second Azure et OpenRouter n'existent ici que par des transports simulés (jamais exécutés contre un compte réel, états `NOT_CONFIGURED`). Le modèle local (Ollama, `llama3.2:latest`), PostgreSQL, Keycloak, la passerelle et les services Stock/Commandes/Catalogue sont **réels** dans les tests d'intégration et e2e.

## 2. Vérifications demandées (étape par étape)

| Exigence | Preuve |
|---|---|
| Deux clients ne voient jamais leurs données respectives | `tests/integration/assistant/test_customer_assistant.py` (customer.a / customer.b : commandes, réparations, actions d'interface) |
| Un client n'obtient aucun outil interne | test unitaire du registre client + test « une demande d'outil interne est refusée même si le modèle la réclame » |
| Un document ou fichier ne peut pas injecter d'instruction exécutable | cellule d'un CSV et nom de produit piégé : traités comme données (`test_an_instruction_written_in_a_cell…`, `test_a_poisoned_product_name…`) |
| Une réception rejouée ne double pas l'incrément | `test_replaying_the_same_document_or_the_same_apply…` (unitaire), `test_a_replayed_document_or_apply…` (réel : stock +5 une seule fois, un seul mouvement) |
| Une défaillance pendant une écriture ne cause pas de double effet | simulé : délai avant/après écriture, clé expirée, reprise après interruption ; **réel** : service Stock arrêté pendant l'application puis relancé (`test_a_stock_service_outage_during_the_write…`) |
| Un fallback préserve contexte et droits | `test_after_a_failover_the_next_provider_receives_a_compatible_context…`, refus jamais contourné (`test_a_refusal_is_never_bypassed…`), outils exécutés avec le jeton de l'utilisateur quel que soit le fournisseur |
| Un changement de droits invalide l'accès au contenu concerné | clé du cache incluant les rôles + revérification des sources (`test_a_change_of_rights_corpus_version…`, `test_a_cached_answer_is_rechecked…`) ; contrôle d'objet côté API métier à chaque lecture |
| Les rapports reproduisent des calculs de référence | valeurs calculées à la main (unitaire) + recalcul indépendant depuis l'API réelle (`test_the_report_totals_equal_an_independent_recomputation…`) |
| Réponses tronquées et appels d'outils incomplets détectés | état `partial` + « […] » (`test_a_truncated_answer_is_marked_partial…`), appel d'outil écrit en texte écarté (existant) |
| Fournisseur inaccessible = NOT_CONFIGURED | `test_extra_providers_are_listed…`, état Azure inchangé (`NOT_CONFIGURED`) |

## 3. Tableau de clôture — fonction — implémentation — preuve — statut — limite restante

| Fonction | Implémentation | Preuve | Statut | Limite restante |
|---|---|---|---|---|
| Assistant client : expliquer ReLoop | règles + corpus public `PUB-*` cité (version) | unitaire, intégration, e2e | vérifié | 4 fiches publiques seulement |
| Assistant client : recherche pièces, compatibilité documentée, informations manquantes | `customer_tools.py` (`compatibility_statement`) | unitaire + intégration | vérifié | jamais de compatibilité non validée |
| Assistant client : comparer des offres | `compare_offers_view` (prix, disponibilité, état, fraîcheur) | unitaire + intégration | vérifié | disponibilité lue à la date affichée |
| Assistant client : commandes et réparations du client connecté | outils avec le jeton du client ; contrôle d'objet par l'API | intégration (2 clients), e2e | vérifié | — |
| Assistant client : préparer demande de réparation / ligne de panier / ouvrir une page | actions d'interface validées par le serveur, accusé du client ; rien soumis | e2e, intégration | vérifié | pas de commande ni de réservation par l'assistant (voulu) |
| Assistant personnel : synthèse activité, sous seuil, plan, rapports | `get_activity_summary`, `analyze_low_stock`, `generate_report` | unitaire + intégration | vérifié | le modèle local 3 B choisit parfois mal l'outil : cas critiques traités par règles |
| Rapports + exports | `reporting.py`, `exports.py`, écran Rapports | unitaire (réf. à la main), intégration (recalcul indépendant), e2e | vérifié | PDF non fourni ; envoi non fourni |
| Réceptions : extraction / validation / exécution | `receipts.py`, `receipt_service.py`, écran Réceptions | 41 unitaires, 8 intégration, 3 e2e | vérifié | qualité contrôlée = déclaration du document ; XLSX 1re feuille |
| Réceptions : idempotence, rejeu, panne en écriture | clés stables, réservation de ligne, vérification avant rejeu | simulé + panne réelle du service Stock | vérifié | journal trop long : contrôle manuel (ligne en échec non rejouable) |
| Application automatique par politique | `receipt_policy`, PUT admin, snapshot de décision | unitaire + intégration | vérifié | désactivée par défaut |
| Alerte de stock bas ne crée jamais de quantité | rapport sans client d'écriture ; automatisation en lecture seule | test de code + test GET-seulement | vérifié | — |
| Automatisations planifiées et événementielles | `automations.py`, `automation_runs` | unitaire (fenêtres, reprise, événement) + exécution manuelle réelle | **partiel** | ordonnanceur avec identité de service **non vérifié** (aucun client créé) |
| Harnais : états, limites, reprise, annulation, journal | agent, task runner, `provider_calls`, `interrupted`/`partial` | unitaire + intégration | vérifié | durée maximale = échec explicite (pas partiel) |
| Routeur multi-fournisseurs, politique de données, sonde | `router.py`, `foundry.py` (Azure, Azure 2, OpenRouter) | unitaire (fournisseurs simulés), état réel | vérifié (simulé) / **non exécuté** (Azure, OpenRouter) | aucun accès Azure ni OpenRouter fourni |
| LiteLLM | évaluation ADR-019 | essai d'installation (2 échecs réseau) | **non vérifié par exécution** | décision sur dossier |
| Contexte à budget, résumé contrôlé, reconstruction après bascule | `context.py` | unitaire | vérifié | résumé extractif simple |
| Cache de réponses documentaires + mesure du cache fournisseur | `ResponseCache`, `cached_tokens` | unitaire + intégration (hit réel) | vérifié (cache applicatif) / **non vérifié** (prompt caching Azure) | cache en mémoire du processus |
| Préférences explicites supprimables | `user_preferences`, API par public | unitaire + intégration | vérifié | 4 clés fermées |
| Observabilité : corrélation, métriques, vue LLM | corrélation tâche→outils→API, métriques Prometheus, `/observability/llm` | intégration | vérifié | pas de tableau Grafana dédié |
| Contrats et documentation | OpenAPI (rapports, réceptions, automatisations, préférences, reprise, sonde), ADR-016 à 019, architecture, fiches | contrat 39/39 | vérifié | — |

## 4. Non fait / limites déclarées
- Azure Foundry, second déploiement Azure, OpenRouter : jamais appelés (aucun accès) ; capacités « testées » seulement par la sonde, non lancée faute de configuration.
- Identité de service des automatisations : **non créée** (création d'une identité = décision de l'administrateur) ; voir ADR-018 pour l'activation.
- Pas d'envoi de rapport (e-mail, webhook), pas de PDF.
- Prompt caching Azure : non mesuré.
- LiteLLM : non exécuté.
- Mobile natif, lecteurs d'écran : non vérifiés (inchangé).
- Le contenu de `.env` n'a pas été affiché ; un traceback de test a toutefois imprimé le mot de passe d'amorçage des comptes de démonstration dans la sortie de l'outil : mot de passe **local de recette**, à régénérer si ce journal est partagé.
