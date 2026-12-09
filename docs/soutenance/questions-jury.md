# Questions probables du jury et réponses honnêtes

Le jury « construit une contradiction » : le but est de défendre des **arbitrages**, pas de prétendre à la perfection. Pour chaque question : la réponse courte, la preuve, la limite à reconnaître.

| Question / contradiction | Réponse courte | Preuve | Limite à dire |
|---|---|---|---|
| « Pourquoi PostgreSQL et pas MongoDB pour les commandes ? » | La dernière pièce ne doit pas être vendue deux fois : cohérence forte, contraintes déclaratives, verrous de ligne (CP dans CAP/BASE) | ADR-001 ; test de réservation concurrente sur PostgreSQL réel | Passage à l'échelle d'abord vertical, puis réplicas de lecture |
| « Et si le catalogue était dans PostgreSQL (JSONB) ? » | Possible (plan B). MongoDB apporte un schéma souple encadré (validateur par catégorie) et l'index texte ; le sujet demande un moteur NoSQL | ADR-002 | Pas de clé étrangère : le lien `product_id` est vérifié par le code |
| « Votre exactly-once est-il réel ? » | Non de bout en bout. Livraison au moins une fois + écritures idempotentes = **effet** exactement une fois. Les transactions Kafka + 2PC vers PostgreSQL étaient disproportionnées | ADR-007 ; arrêt brutal de Spark testé | Un événement très en retard (> 10 min) n'est pas compté dans une fenêtre déjà close du streaming : seul le batch le reflète |
| « Pourquoi Keycloak et pas le service Auth du sujet ? » | Écrire l'émission de jetons, la rotation des refresh tokens et le stockage de mots de passe soi-même est un risque sans valeur pédagogique. Les contrôles 401/403/RBAC restent complets | ADR-keycloak-identity ; 76 tests d'authentification | Écart avec le schéma `auth` du sujet, assumé ; un changement de rôle n'est vu qu'à l'expiration du jeton |
| « Pourquoi une Saga orchestrée plutôt que chorégraphiée ? » | État visible, rejouable, testable sans Kafka ; la chorégraphie est le plan B | ADR-006 | `orders-service` connaît le déroulé |
| « Que se passe-t-il si le paiement répond lentement ? » | Jamais de refus sur timeout : état « paiement inconnu », réconciliation par consultation ; clés d'idempotence déterministes | Tests de panne de `payment-service` | Un paiement réussi + réservation perdue demande une intervention (visible dans les diagnostics) |
| « Votre alerte de saturation d'entrepôt passe-t-elle par Kafka et Spark ? » | **Non** : la capacité n'est pas dans les événements ; le taux est calculé par le back-office depuis l'API entrepôts | ADR-007 | Écart avec l'énoncé de l'onglet Logistique (volets 2 et 4) |
| « Où est la pseudonymisation de l'email ? » | Dès la zone staging : l'identifiant client devient un code HMAC à clé (clé hors dépôt) et toute adresse qui apparaîtrait est remplacée par son code ; l'e-mail est de plus interdit par le contrat d'événement | `docs/adr/ADR-015-pseudonymisation-du-lac.md`, `tests/integration/data/test_pseudonymisation.py` | raw reste la copie brute à accès restreint |
| « Montrez que ça tient à Black Friday » | Pas de test de charge sérieux : un courtier, un nœud Spark. Mesure locale seulement (~420 requêtes/s par la passerelle, sans conclusion de capacité) ; on sait où partitionner (clé = agrégat, 3 partitions) | `docs/architecture/gateway.md` | À ne jamais présenter comme une preuve de scalabilité |
| « Votre recommandation est-elle de l'IA ? » | Une seule partie est un modèle entraîné : « souvent acheté avec » (un vecteur par produit, appris par descente de gradient). Le reste : règles transparentes, sac à dos exact, lissage exponentiel comparé à une moyenne. Aucun modèle de langage ici | `docs/dossier` §8 ; tests unitaires | Prévision sur 7 semaines, gains de 0,4 à 8 % : indicative ; coût d'achat estimé par le prix catalogue |
| « Pourquoi le modèle de prévision est-il parfois moins bon ? » | Parce qu'on le compare honnêtement à la moyenne récente et qu'on garde la meilleure méthode (moteurs : moyenne) | Écran Approvisionnements | Historique trop court pour une saisonnalité |
| « Qui garantit qu'une pièce « contrôlée » l'est vraiment ? » | Un exemplaire n'est disponible qu'après un contrôle qualité enregistré (grade, contrôleur, date) ; historique immuable | Tests des exemplaires | Les données de démonstration sont synthétiques |
| « La CI tourne-t-elle ? » | En local, oui : un contrôle s'exécute à chaque commit. Le workflow GitHub **n'a jamais tourné** (pas de dépôt distant, rien n'est publié) | `ci/README.md`, `.github/workflows/ci.yml` | À lancer sur un dépôt réel |
| « Votre démarrage en une commande fonctionne-t-il à froid ? » | Sur la pile déjà construite, oui. **Jamais essayé sur une machine vierge** ; la construction de MinIO a échoué derrière un proxy TLS | `scripts/up.py` | Une image MinIO officielle n'est plus disponible : version compilée, non maintenue (ADR-008) |
| « Qu'avez-vous *vraiment* vérifié sur mobile ? » | Rien en natif : pas d'émulateur. Le web est testé de 360 à 1440 px dans Chromium | 183 scénarios navigateur (8 décembre) | Android, iOS, lecteur d'écran, Firefox, Safari non testés |
| « Pourquoi 20 000 € de seuil de refus et pas 200 € ? » | Règle de démonstration paramétrable : défaut qui laisse aboutir les commandes de démonstration ; 200 € s'obtient par une variable | `docs/architecture/saga-and-resilience.md` | — |
| « Votre assistant utilise-t-il Azure ? » | **Non, pas à ce jour** : l'adaptateur Azure/Foundry est écrit et testé avec un transport simulé, mais aucun accès Azure n'a été fourni donc il n'a jamais appelé Azure ; l'état affiché est « non configuré ». Le chemin qui fonctionne est le secours local (Llama via Ollama) | Page Assistant, badges ; `GET /v1/assistant/status` ; `docs/innovations/A6-assistant-interne/foundry/` | Aucun agent Foundry publié |
| « Que se passe-t-il si Azure tombe ? » | Le routeur bascule vers Llama, sans rejouer les actions déjà faites, et affiche « mode dégradé ». Un refus 401/403 ou un filtre de sécurité ne bascule **pas** (pas de contournement) | Démonstration réelle avec un point d'accès fermé : `docs/innovations/A6-assistant-interne/evidence/` | Simulation d'injoignabilité, pas une panne Azure |
| « L'assistant peut-il modifier ou acheter ? » | Non. Il ne peut écrire que deux choses : une proposition d'action d'interface et un brouillon d'achat. Approuver et exécuter exigent un administrateur différent du créateur, sur la version et l'empreinte exactes ; l'exécution est simulée | Tests d'intégration et e2e A9 | Fournisseurs simulés |
| « Et si un document contient une instruction piégée ? » | Les résultats d'outils sont des données non fiables et le serveur refuse toute route non autorisée au rôle, même si le modèle obéit | Test unitaire avec un modèle scripté qui obéit | Pas testé avec un vrai modèle |
| « Le petit modèle local est-il fiable ? » | Non, et nous l'avons mesuré : il oublie parfois un filtre, écrit un appel d'outil en texte, ou a appelé un outil d'écriture sans demande (corrigé par une garde d'intention). Les garde-fous limitent les dégâts sans rendre le modèle fiable | `docs/innovations/A6-assistant-interne/evaluation.md` | Non déterministe |
| « Votre recommandation est-elle meilleure qu'un classement par popularité ? » | Le gain principal vient de l'éligibilité (une pièce incompatible n'est jamais proposée : 0 violation contre 67 % pour la popularité seule dans la simulation). Sur le classement lui-même, V1 n'est pas distinguable de « popularité + éligibilité » pour une réparation ; elle l'est pour le rail atelier. Données **synthétiques** | `docs/innovations/A4-recommandation/evaluation.md` | Aucune performance réelle prouvée |

## Réponses à préparer à plusieurs voix
1. **Le plus gros risque restant** : démarrage à froid et CI non exécutée (voir `docs/audit-fiche-projet.md` §5).
2. **Ce qu'on referait autrement** : mesurer la charge tôt, produire des événements de navigation, publier la capacité d'entrepôt dans les événements, démarrer la CI dès le premier jour.
3. **Ce qui a été trouvé par les tests** (à citer) : anciennes propositions affichées après une nouvelle recherche ; jeton de compte de service expirant en cours de suite ; contenu rogné sur téléphone détecté en regardant une capture.

## Questions ajoutées le 23 novembre 2026
| Question probable | Réponse honnête | Preuve |
|---|---|---|
| « Vos photos sont-elles celles des pièces vendues ? » | Non : photos réelles sous licence d'une **famille** de pièces, légendées « illustratives » ; « Photo indisponible » sinon | `docs/assets/README.md` |
| « Pourquoi plafonner la génération de l'assistant ? » | Un modèle local de 3 milliards de paramètres est entré en boucle (3 650 jetons, délai de 180 s dépassé) ; plafond de 800 jetons et troncature signalée | `validation-20261123/RAPPORT.md` §1 |
| « Que fait l'assistant d'une demande ambiguë ou mixte ? » | Il garde tous ses outils et peut poser une question ; seule une question purement procédurale est limitée à la recherche documentaire ; aucune écriture sans demande d'achat | tests `test_assistant_behaviors.py` |
| « Le démarrage en une commande marche-t-il sur une machine vierge ? » | Sur une copie vierge locale, oui, avec le certificat d'entreprise derrière l'interception TLS ; pas essayé sur une autre machine | `validation-20261123/12` à `17` |
| « Pseudonymisation ou anonymisation ? » | **Pseudonymisation** : même client = même code, ré-identifiable par qui détient la clé et la table des clients ; donc donnée personnelle (RGPD). **Pas** d'anonymisation | ADR-015, `scripts/pseudonym_reidentify.py` |
| « La CI tourne-t-elle ? » | Le job `fast` a été rejoué en local dans un dossier neuf ; **jamais sur GitHub** | `10-ci-local-*.txt` |

## Questions ajoutées le 8 décembre 2026
| Question probable | Réponse honnête | Preuve |
|---|---|---|
| « Pourquoi gRPC en plus de REST ? » | Pour les lectures internes fréquentes et groupées : 40 produits en un appel (1,5 ms) au lieu de 40 appels REST (78,9 ms) ; le gain vient surtout du regroupement. REST reste le contrat des navigateurs | ADR-021, `docs/evidence/grpc-vs-rest-20261207.txt` |
| « Faites-vous du streaming gRPC ? » | Oui, du streaming serveur : la prévision reçoit les mouvements de stock par paquets de 200, le serveur n'avance que si le client suit. Un message par ligne était plus lent que le REST, d'où les paquets. Pas de flux client ni bidirectionnel : aucun besoin | ADR-021, `grpc-streaming-20261208.txt` |
| « Un certificat interne est volé : que faites-vous ? » | On le révoque : le serveur le refuse à l'appel suivant, même sur une connexion ouverte (environ 1 minute dans Kubernetes) ; autorité locale, commande manuelle | `test_grpc_revocation.py`, README Kubernetes |
| « Comment les services se trouvent-ils ? » | Sous Compose, par le DNS de Docker ; dans Kubernetes, `Service` et `EndpointSlice` forment le registre, tenu à jour par les sondes | ADR-024 |
| « Avez-vous de la haute disponibilité ? » | Non. Deux copies par service et un nœud vidé sans erreur sur des lectures, mais sur une seule machine, avec bases, Keycloak, Kafka et Spark en un exemplaire. En production : plusieurs machines et bases répliquées | `kubernetes-20261208-pipeline.txt` |
| « Un double clic crée-t-il deux commandes ? » | Non : clé d'idempotence ; chaque POST a un test de rejeu et d'envois simultanés. Un défaut réel a été trouvé ainsi (double acceptation d'une réparation) | `docs/idempotence.md` |
| « Pourquoi un `auth-service` si Keycloak existe ? » | C'est une façade demandée par le cours : aucun mot de passe, aucun jeton signé ; les applications parlent toujours à Keycloak | ADR-025 |
| « GraphQL ne fait-il pas un appel par produit ? » | Non : un DataLoader regroupe la disponibilité d'une page en un seul appel au Stock | ADR-023 |

## « Souvent acheté avec » et remises

| Question | Réponse courte | Preuve | Limite à dire |
|---|---|---|---|
| « Sur quelles données est entraîné le modèle ? » | 4 000 paniers **simulés** par nos soins : 70 commandes de démonstration ne suffisent pas | `ml/simulate_baskets.py` | Le modèle ne connaît que les habitudes que nous avons inventées |
| « Est-il meilleur qu'une simple requête ? » | À peine : 0,850 contre 0,848 pour le comptage « achetés ensemble » (popularité 0,250, hasard 0,111). Nous le disons tel quel | ADR-026 | À réévaluer sur de vrais achats |
| « Le client peut-il tricher sur la remise ? » | Non : l'interface n'envoie aucun prix ; orders-service calcule la remise pour le devis et pour la commande | `OfferPricing`, `test_offers.py` | Deux commandes au même instant pourraient profiter deux fois de la remise « après achat » |
| « Qui décide des remises ? » | Le modèle propose les paires, un administrateur les publie (10 % par défaut, 30 % au plus) et peut les retirer | `scripts/publish_offers.py` | Publication manuelle ; aucun effet sur les ventes mesuré |
| « Et un produit ajouté ce matin ? » | Il est proposé tout de suite s'il partage un équipement avec des pièces connues (classement estimé, signalé à l'écran) ; une commande réentraîne le modèle | `test_offers.py`, `scripts/retrain_recommendations.py` | Estimation non mesurée ; réentraînement manuel |

## Chatbot : RAG et fine-tuning

| Question | Réponse courte | Preuve | Limite à dire |
|---|---|---|---|
| « Est-ce un vrai RAG ? » | Oui : embeddings `bge-m3`, droits appliqués avant la recherche, source citée. Bon passage dans les 3 premiers 72 % du temps, contre 46 % par mots-clés | ADR-027, `ml/eval_rag.py` | 8 documents seulement ; 1 question sur 4 ne trouve pas le bon passage |
| « Avez-vous fine-tuné un modèle ? » | Oui : Qwen 1,5 B, LoRA, 466 exemples, Colab T4, 26 minutes. Il cite le bon document 74 à 87 % du temps (llama3.2 : 40 %) et refuse quand l'information manque 83 % du temps (llama3.2 : 4 %) | ADR-027, `ml/evaluate_llm.py` | Il récite beaucoup (perte quasi nulle) et refuse à tort 1 fois sur 5 |
| « Pourquoi ne pas tout confier à ce modèle ? » | Il sait rédiger à partir d'extraits, pas piloter les outils ; ceux-ci restent à llama3.2 et aux règles | `app/services/agent.py` | Deux modèles à maintenir |

## Livraison, annulation et Airflow

| Question | Réponse courte | Preuve | Limite à dire |
|---|---|---|---|
| « Le client peut-il annuler ? » | Oui, tant que le livreur n'a pas pris le colis, avec un motif obligatoire ; le paiement est remboursé (simulation) et le stock remis | ADR-028, `test_delivery.py` | Transporteur et remboursement simulés ; course à la milliseconde possible |
| « Deux annulations en même temps ? » | Un seul remboursement et une seule remise en stock (test d'envois simultanés) | `test_burst_services.py` | — |
| « Le chatbot peut-il annuler pour moi ? » | Non : il dit si c'est possible et ouvre la page ; vous choisissez le motif et confirmez | `test_customer_commerce.py` | — |
| « À quoi sert Airflow ici ? » | À superviser la chaîne Kafka -> Spark Streaming (toutes les 5 minutes) et à contrôler les événements contre le contrat (toutes les 15 minutes) | ADR-029 | Il ne démarre pas Spark ; interface sans authentification, en local seulement |
| « Pourquoi le contrôle de contrat est-il rouge ? » | Il a trouvé de vrais messages invalides laissés par les scénarios de panne : c'est sa fonction | `airflow-20261209.txt` | Reste rouge tant qu'ils sont dans les 200 derniers messages |
