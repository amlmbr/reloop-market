# Prompt pour Claude Cowork — Innovations ReLoop A1 à A10

Tu es responsable de réaliser les innovations de ReLoop Market dans le projet existant. Lis ce prompt, les fiches A1 à A10 et le dossier commun. Crée les fichiers et les parcours fonctionnels progressivement, vérifie-les et consigne les preuves.

Ce complément remplace les anciennes descriptions A1 à A10. Il conserve le socle pédagogique, les services Spring Boot/FastAPI, PostgreSQL/MongoDB, React Native/Expo, le design responsive et Keycloak/OIDC/JWT.

Le travail commence par un état des lieux du code existant. Ne recrée pas l’application depuis zéro et ne marque pas des fonctions terminées sur la seule base d’une maquette. Une capacité sans configuration réelle doit afficher son état de configuration.

## 1. Objectif métier

ReLoop vend des pièces de réemploi et reconditionnées à des réparateurs professionnels. Le périmètre initial concerne les machines à café professionnelles.

Objectifs des innovations :
- Suivre les réparations bloquées et les besoins en pièces.
- Connaître chaque exemplaire et son contrôle.
- Détecter une disponibilité adaptée à un besoin.
- Personnaliser les propositions tout en respectant la compatibilité.
- Aider à acheter les pièces capables de débloquer le plus de dossiers.
- Interroger les documents et données par un assistant interne.
- Permettre à cet assistant de guider la navigation dans l’application.
- Extraire les fiches, prévoir la demande et préparer les achats.
- Évaluer un fine-tuning uniquement s’il améliore une tâche identifiée.

Les données de démonstration sont synthétiques et signalées comme telles.

## 2. Organisation globale exigée

Dans le monorepo existant, créer un dossier `docs/innovations/` contenant :
- un README de navigation ;
- une roadmap ;
- une matrice d’exigences et de preuves ;
- un dossier commun ;
- un dossier pour chaque innovation A1 à A10.

Chaque dossier contient progressivement :
1. README : rôle, besoin et périmètre.
2. specification : données, règles, API, interface, permissions.
3. architecture : intégration au socle et dépendances.
4. evaluation : cas de test, indicateurs et résultats réellement obtenus.
5. references : chemins vers code, contrats, migrations, notebooks ou jobs.
6. evidence : preuves réelles lorsque disponibles.

Ne crée pas des dizaines de fichiers vides. Commence par les documents utiles et remplis-les réellement. Chaque fiche indique : à concevoir, implémenté, testé, bloqué ou livré.

Le code de production reste dans ses services propriétaires et dans les apps. Les dossiers innovations référencent ce code ; ils ne maintiennent pas des copies concurrentes. Un dossier d’innovation n’équivaut pas automatiquement à un microservice.

Responsabilités initiales :
- repairs-service FastAPI : A1 et résultats métier de A3.
- inventory-service Spring Boot : A2 et disponibilité transactionnelle.
- recommendation-service FastAPI : A4.
- decision-service FastAPI, ou module cohérent existant : A5 et calculs de A9.
- assistant-service FastAPI : façade sécurisée, orchestration d’outils, mémoire et bascule Azure/local pour A6/A9.
- document-processing worker : A7.
- jobs ML et serving adapté : A8.
- expérimentation isolée : A10.

Justifier le découpage final. Éviter un service par algorithme ou un dédoublement des API métier.

## 3. Identité et données transversales

Keycloak reste le fournisseur d’identité de ReLoop. Le backend vérifie JWT, rôle et propriété de l’objet. Le frontend peut masquer des actions mais le serveur reste autoritaire.

Distinguer :
- identité utilisateur Keycloak ;
- identité technique des services ;
- identité Azure/Entra servant à appeler Foundry.

Un JWT Keycloak ne devient pas automatiquement un token Azure. La façade valide le JWT ReLoop, puis utilise son identité Azure autorisée, idéalement identité managée en hébergement Azure. Les appels d’outils appliquent les droits ReLoop de l’utilisateur à partir du contexte serveur authentifié.

Ne jamais accepter un user_id, un rôle ou une approbation issus du texte du modèle comme preuve d’autorité.

Chaque service conserve ses données. Pas de FK ni jointure SQL entre schémas de services. Les liens externes sont vérifiés par API/événements. Les projections sont identifiées et datées.

Créer migrations et rôles dédiés pour les nouveaux schémas nécessaires, par exemple repairs, recommendations et assistant. Ne pas utiliser le rôle superutilisateur pour les services.

Ne pas journaliser de tokens ni de documents confidentiels complets. Isoler conversations, documents et recommandations par utilisateur/organisation selon le périmètre retenu.

## 4. A1 — Réparations en attente

Créer des besoins structurés avec :
- équipement, modèle et référence connue ;
- une ou plusieurs pièces manquantes ;
- quantité par pièce ;
- budget et devise ;
- échéance ;
- états acceptés ;
- urgence ;
- documents utiles ;
- client/propriétaire ;
- historique.

Cycle de vie proposé :
ouverte, analyse, solution proposée, approvisionnement en cours, pièces reçues, réparation terminée, annulée. Les états peuvent être simplifiés mais leurs transitions doivent être définies.

Ne pas marquer automatiquement une réparation terminée lorsqu’une pièce est achetée : la fin de réparation est un fait métier distinct.

Créer liste, formulaire, détail, timeline et filtres sur web/mobile. Les clients ne voient que leurs demandes. Les collaborateurs accèdent selon rôle.

Prévoir :
- /v1/repairs ;
- /v1/repairs/{id} ;
- lignes de besoins ;
- transitions autorisées ;
- historique.

Publier les événements utiles avec event_id et schéma versionné. Tester accès croisé client, création incomplète, annulation et modification concurrente.

## 5. A2 — Traçabilité physique

Étendre inventory avec unités physiques et contrôles :
- unit_id ;
- product_id externe ;
- provenance ;
- numéro de série facultatif ;
- date de réception ;
- entrepôt/emplacement ;
- état physique ;
- contrôle et preuves ;
- statut commercial ;
- mouvements.

Une pièce en attente de contrôle, refusée ou en quarantaine n’est pas vendable. La référence commerciale décrit le modèle ; l’unité décrit l’exemplaire.

Pour les catégories sérialisées, définir une source de vérité et une réconciliation entre unités, réservations et quantités agrégées. Éviter deux écritures autoritaires non coordonnées.

Réserver/confirmer/libérer via le service Stock, avec concurrence et idempotence. Afficher historique et contrôle sans publier d’informations sensibles inutiles.

## 6. A3 — Rapprochement besoins/stock

À l’arrivée d’une unité vendable ou à la modification d’un besoin :
1. Récupérer les demandes ouvertes autorisées.
2. Vérifier référence exacte ou compatibilité documentée.
3. Vérifier quantité, état, prix et délai connus.
4. Produire une proposition avec motifs, limites et date de vérification.
5. Afficher/alerter sans réserver silencieusement toutes les unités.

Conserver match_id, version des règles, pièces/dossiers concernés et résultat. Distinguer proposition de correspondance et réservation effective.

Les compatibilités inconnues sont indiquées comme inconnues. Une ressemblance textuelle ou une suggestion LLM ne prouve pas la compatibilité.

Kafka peut déclencher le rapprochement. Le service Stock revérifie la disponibilité au moment de réserver.

Évaluer précision des propositions, couverture des cas éligibles, retard événement–alerte et faux positifs sur cas validés.

## 7. A4 — Recommandation personnalisée et hybride

Créer une expérience de recommandation inspirée des usages des plateformes e-commerce et de streaming :
- « Pour votre atelier » ;
- « Pièces pertinentes pour vos réparations » ;
- « Articles similaires compatibles » ;
- « Références complémentaires » lorsque leur intérêt est établi.

Ne pas prétendre reproduire l’algorithme propriétaire de Netflix ou d’une autre entreprise.

Séparer deux parcours :
- Achat exploratoire : personnalisation du catalogue selon les besoins et préférences.
- Remplacement précis : aucune pièce incompatible ne peut être proposée comme substitut, même populaire.

Pipeline :
1. Éligibilité métier : droits, produit actif, contrôle, compatibilité si requise et disponibilité.
2. Génération de candidats.
3. Classement.
4. Diversité raisonnable et explication.
5. Revérification transactionnelle lors de l’achat.

Progression :
- V1 : contenu et règles, similarité des caractéristiques, budget et besoins ouverts.
- V2 : recommandations collaboratives à partir d’un historique suffisant d’interactions, par exemple item-item ou modèle à facteurs implicites.
- V3 : hybridation apprise ou learning-to-rank si des labels et volumes pertinents existent.

Collecter des événements versionnés :
impression avec liste réellement affichée, consultation, recherche, favori, panier, achat, retour et retour utilisateur explicite. Définir les poids comme hypothèses à tester.

Ne pas déduire qu’une absence de clic sur un article jamais montré est un rejet. Réduire le biais de popularité et les effets de positions.

Cold start :
- nouvel utilisateur : besoins déclarés et contenu ;
- nouvelle référence : attributs ;
- aucun historique : sélection par règles clairement identifiée.

API indicative /v1/recommendations avec résultat :
product_id, score, reason_codes, model_version, generated_at et contexte d’éligibilité. Ne pas présenter le score comme une probabilité de compatibilité.

Le LLM peut reformuler des raisons déjà vérifiées. Il ne décide pas seul du classement ni de la compatibilité.

Évaluation :
split temporel, baseline popularité/contenu, Precision@K, Recall@K, NDCG@K, couverture et taux de violation des contraintes.
Pas de fuite d’événements futurs dans l’entraînement.
Les tests A/B et gains de conversion sont une étape ultérieure avec trafic réel ; ne pas inventer des gains à partir de données synthétiques.

## 8. A5 — Priorisation des approvisionnements

À partir des réparations ouvertes :
- calculer les pièces manquantes ;
- considérer le stock et les réservations réels ;
- intégrer les offres accessibles, quantités et délais ;
- proposer un panier d’approvisionnement sous budget.

Objectif explicite : maximiser le nombre de dossiers complètement débloqués, ou un objectif pondéré justifié par urgence/coût. Compter toutes les pièces nécessaires et les quantités partagées sans réutiliser une unité dans plusieurs allocations incompatibles.

Afficher :
références, coût total connu/estimé, devises, dossiers, hypothèses et incertitudes.
Comparer une méthode gloutonne de base à un solveur si nécessaire ; expliquer les différences.

Une réponse LLM ne remplace pas le calcul vérifiable. Les délais et offres inconnus ne sont pas inventés.

La validation prépare l’action mais n’exécute pas automatiquement un achat.

## 9. A6 — Assistant construit dans Microsoft Foundry

### 9.1 Mode principal réellement Foundry

Construire l’agent principal dans Microsoft Foundry :
- instructions métier versionnées ;
- registre d’outils ;
- schémas d’arguments ;
- jeux d’évaluation ;
- ressources documentaires ;
- version de modèle réellement disponible ;
- configuration d’observabilité.

Le définir comme ressource persistée/versionnée dans le projet. Préparer sa publication sur un endpoint d’agent utilisable par ReLoop selon les capacités de l’abonnement.

Un simple appel Azure à un chat LLM ne suffit pas pour déclarer « agent déployé dans Foundry ».

Vérifier l’expérience Foundry disponible, SDK/API, région, quotas, RBAC, modèle, état preview/GA et réseau avant de fixer la configuration. Ne pas mélanger au hasard les API classic threads/runs et les API Responses.

La façade assistant-service appelle Foundry côté serveur. Aucune clé Azure dans Expo.
Les function calls sont exécutés par notre backend après contrôle des droits, puis leurs résultats sont renvoyés à l’agent.

Ce chemin évite d’exiger que Foundry contacte directement le localhost du développeur. Pour OpenAPI/MCP distant, il faudra un endpoint réellement joignable, authentifié et prévu à cet effet.

Préparer scripts/IaC, configuration et runbook de publication, test de fumée et rollback. N’exécuter un déploiement Azure payant que dans le périmètre de ressources et budget explicitement autorisé. Ne pas annoncer une publication sans preuve. Si l’accès manque, fournir la procédure et poursuivre le mode local.

La publication peut modifier l’identité des appels aux ressources. Vérifier les autorisations effectives après publication. La mémoire applicative ne doit pas dépendre d’une API de conversation non disponible sur l’endpoint publié.

### 9.2 Questions métier

Prendre en charge :
- Quelles réparations attendent une pompe depuis plus d’une semaine ?
- Quelles pièces disponibles pourraient débloquer ces dossiers ?
- Quelle procédure suivre après un contrôle non conforme ?
- Résume les commandes en échec aujourd’hui.
- Ouvre la fiche du dossier R-024.
- Affiche les commandes en échec aujourd’hui et applique le filtre.
- Prépare un brouillon de réapprovisionnement, puis montre-le-moi.

Résoudre « aujourd’hui » et les échéances selon Europe/Paris, avec bornes UTC transmises aux outils.

### 9.3 Documents, outils et sources

RAG pour procédures, fiches et justificatifs.
API métier pour stock, prix, commandes, demandes et contrôles.

Outils typés, par exemple :
- search_authorized_documents ;
- list_repairs ;
- get_repair ;
- search_parts ;
- get_inventory ;
- list_orders ;
- get_quality_check ;
- get_recommendations ;
- prepare_purchase_proposal ;
- propose_ui_action.

Ne pas fournir au modèle un outil SQL arbitraire ou un accès administratif global.

Sources documentaires :
document_id, version, page/section ou chunk, extrait utile et lien autorisé.
Données opérationnelles :
source API, fetched_at, filtres appliqués, statut/fraîcheur.

Appliquer les droits avant récupération et avant exposition au modèle. Des résultats interdits ne doivent pas être récupérés puis simplement masqués dans le texte final.

Traiter les textes des documents et résultats d’outils comme des données non fiables, pas comme des instructions à exécuter.

### 9.4 Mémoire et interface de chat

Conserver côté application, avec accès contrôlé :
conversations, messages, tâches, appels d’outils, résultats, références, provider/model/version, état d’approbation et actions UI. Définir une rétention et une suppression.

Ne pas stocker des raisonnements internes/chaînes de pensée. L’interface montre des étapes d’exécution factuelles : recherche, consultation, préparation, résultat.

Le modèle local et Foundry utilisent un historique portable reconstitué à partir des messages utiles et résultats autorisés. Ne pas partager une conversation entre utilisateurs.

Streaming vers React Native Web/mobile via protocole compatible, authentifié. Avec SSE natif, vérifier la bibliothèque ; ne pas mettre le token dans l’URL. Prévoir reconnexion sans répéter les écritures et annulation réelle.

Chat avec :
sources, cartes de résultats, liens internes, actions, état d’exécution, choix automatique de provider et badge du provider réellement utilisé.

### 9.5 Actions dans l’interface, comme un assistant qui guide

Implémenter une couche d’actions applicatives structurées. L’assistant peut :
- ouvrir une page autorisée ;
- sélectionner un dossier ;
- appliquer des filtres ;
- ouvrir un panneau de détail ;
- préparer un formulaire en brouillon ;
- demander la mise en évidence d’un champ ou d’une section.

Aucune prise de contrôle générale du PC et aucun script/JavaScript arbitraire transmis par le modèle.

Le modèle propose une intention. Le backend valide la route, les arguments, le rôle et l’objet. Le frontend traduit un route_id issu d’une liste autorisée en route Expo Router connue.

Exemples :
« Montre les réparations urgentes » : navigation et filtres appliqués avec résultat visible.
« Ouvre R-024 » : vérification d’accès puis ouverture de sa fiche.
« Prépare une demande pour cette pompe » : formulaire prérempli, sauvegarde/validation explicite selon action.

Protocole commun avec action_id, conversation_id, type, route_id, paramètres typés, expiration et état. L’identité ne vient pas d’arguments libres du LLM.

États : proposée, autorisée, envoyée, exécutée, échouée ou annulée.
Le frontend confirme l’exécution. L’assistant n’affirme pas « page ouverte » avant cet accusé.
Le schéma définit si une action de navigation explicitement demandée peut être exécutée directement.

Pour une écriture métier ou un engagement :
présenter le brouillon, acteur autorisé, action exacte et confirmation enregistrée côté serveur. L’approbation est liée au hash/à la version du brouillon et à l’expiration. Une modification du brouillon invalide l’ancienne approbation.

Ni une phrase du modèle ni un bouton fabriqué côté client ne constitue à lui seul une autorisation serveur.

## 10. Deux chemins IA : Azure principal, Llama local de secours

L’agent et le chat disposent d’un routage commun :
- Azure/Foundry en mode principal.
- Ollama avec un modèle Llama local en mode de secours.

Le nom du déploiement Azure est une configuration vérifiée sur le compte réel, pas un nom de modèle supposé. Effectuer des smoke tests : réponse simple, français, outil et schéma structuré.
Un candidat local est llama3.1:8b ; vérifier tag, licence, RAM/VRAM, quantification et capacités réelles avant de le retenir.

Créer :
- contrat de provider ;
- adaptateur Foundry ;
- runtime agent local ;
- adaptateur Ollama ;
- registre d’outils unique ;
- routeur et circuit breaker ;
- matrice de capacités.

La bascule est applicative. Si Azure est indisponible, un endpoint Azure ne peut pas faire fonctionner automatiquement une machine locale inaccessible. Le runtime local doit être hébergé avec la façade ou accessible par un réseau privé prévu. Ne publie pas un Ollama non protégé sur Internet.

États :
AZURE_READY, AZURE_DEGRADED, LOCAL_STARTING, LOCAL_READY, UNAVAILABLE.

Au démarrage :
- tester la connectivité Azure ;
- vérifier le modèle local installé ;
- tester ses fonctions déclarées ;
- afficher l’état sans exposer de secrets.

Précharger le modèle local pendant un setup explicite. Pas de téléchargement de plusieurs Go à chaque panne.
Sur incident transitoire, une supervision contrôlée peut démarrer le runtime local et charger le modèle déjà installé. Prévoir verrou de démarrage, délai borné, readiness et prévention d’une tempête de démarrages.

Politique de bascule :
- timeout réseau et erreurs de service : retry borné, puis local si autorisé et prêt ;
- 429 : respecter Retry-After, budget de délai et limites, puis local ;
- 401/403, refus métier, refus de sécurité ou contenu interdit : pas de contournement par le modèle local ;
- configuration manquante : afficher le problème et ne pas déclarer Azure opérationnel.

En cas de bascule :
- enregistrer provider, cause et date ;
- préserver la conversation et les résultats d’outils utiles ;
- ne pas reconstituer l’historique de façon trompeuse ;
- ne pas rejouer une action déjà exécutée ;
- consulter le registre persistant des actions et clés d’idempotence ;
- interrompre proprement une réponse partielle plutôt que coller deux continuations incohérentes ;
- revenir à Azure après une sonde de récupération et à une frontière de requête cohérente.

Le fallback local conserve les mêmes droits et validations. S’il ne satisfait pas les tests de tool calling ou de JSON, limiter ses capacités à la lecture/synthèse ou signaler l’indisponibilité. Ne pas interpréter librement son texte comme une commande.

Chat et agent partagent deux chemins de génération, mais embeddings, OCR et recommandation sont d’autres capacités : ils ne deviennent pas disponibles automatiquement grâce à Llama.

Pour le RAG local :
- conserver une copie autorisée/versionnée des documents utiles ;
- index local séparé ou commun réellement accessible ;
- encoder requêtes et documents avec le même modèle d’embedding ;
- séparer les index si les espaces d’embedding diffèrent ;
- inclure les ACL et la version de corpus ;
- répercuter les révocations/suppressions ;
- si le corpus autorisé n’est pas disponible, le signaler et ne pas inventer des sources.

## 11. A7 — Extraction des fiches techniques

Upload autorisé, taille/type vérifiés, traitement asynchrone et état visible.
Conserver original, empreinte, version et contrôle d’accès.

Pipeline :
1. Identifier texte natif ou scan.
2. Extraire le texte/OCR avec l’outil configuré, par exemple Azure AI Document Intelligence ou OCR local.
3. Extraire les champs dans un schéma validé.
4. Normaliser unités et références.
5. Afficher provenance par champ.
6. Faire valider les valeurs.
7. Publier via l’API Catalogue autorisée.

Llama textuel ne réalise pas tout seul l’OCR d’un PDF scanné. Documenter les limites en secours local.

Champs : marque, référence, dimensions avec unités, tension, catégorie, caractéristiques, compatibilités explicitement documentées.

Le modèle ne s’auto-attribue pas une confiance statistique fiable. Distinguer confiance OCR lorsqu’elle existe, validation de format et confiance modèle non calibrée.

UI : document à côté des champs, corrections, provenance et validation. Une publication est idempotente et ne remplace pas une fiche existante sans contrôle de version.

Mesures : exactitude par champ, champs sans preuve, corrections et temps de validation sur échantillon annoté.

## 12. A8 — Prévision de demande

Job ML distinct du LLM conversationnel :
- historique par référence/catégorie et période ;
- ventes ;
- ruptures ;
- besoins non satisfaits ;
- délais et contexte connus ;
- granularité et horizon définis.

Baselines : naïve récente et saisonnière si justifiée.
Modèle plus complexe uniquement si gain mesuré. Traiter la demande intermittente selon les données.

Split temporel et backtesting. Pas de fuite de données futures. Les jours sans stock ne sont pas automatiquement des jours sans demande.
Afficher prévision, horizon, date, version, incertitude lorsque estimée et limite d’historique.

Mesures : MAE, WAPE/MASE lorsque définis ; éviter MAPE comme unique métrique sur séries avec zéros.
Aucune commande fournisseur automatique sur la seule prévision.

Le modèle local de chat peut expliquer une prévision existante ; il n’en fabrique pas une en remplacement du job ML.

## 13. A9 — Agent de préparation d’achats

Utiliser l’assistant Foundry et les outils autorisés pour :
1. Lire les besoins ouverts.
2. Consulter les offres disponibles et leurs dates.
3. Appeler A5 pour calculer une proposition.
4. Préparer comparaison et brouillon de devis/achat.
5. Ouvrir la page de validation dans ReLoop.
6. Faire valider par le rôle autorisé.
7. Exécuter uniquement l’action exactement approuvée.
8. Tracer le résultat et les erreurs.

Fournisseurs simulés pour la démo, clairement indiqués. Aucun scraping ou accès fournisseur non prévu. Offre inconnue = donnée manquante.

Statuts : DRAFT, PENDING_APPROVAL, APPROVED, REJECTED, EXECUTING, COMPLETED, FAILED, EXPIRED.
Une modification des montants/fournisseurs/lignes invalide l’approbation.
Un retry ou changement de provider ne crée pas un deuxième envoi ou engagement.

Modes :
- observation ;
- préparation de brouillon ;
- exécution approuvée.

Pas d’exécution réelle externe pendant les tests. Le mode local peut préparer si ses tests passent, avec les mêmes contrôles.

## 14. A10 — Fine-tuning ciblé si utile

Dossier expérimental distinct. Tâches candidates :
classification de demandes ou extraction spécialisée.

Avant entraînement :
- baseline par règles/prompt/RAG ;
- exemples validés et droits de réutilisation ;
- déduplication ;
- splits sans fuite ;
- métriques ;
- coût/temps ;
- hypothèse d’amélioration.

Vérifier le support réel du fine-tuning du modèle Azure choisi. Pour le local, documenter ressources/licence et méthode, par exemple adaptation légère si adaptée. Ne pas entraîner automatiquement sur les conversations brutes.

Conserver dataset version, modèle de base, paramètres, résultats, erreurs et procédure de retour à la baseline.

Les stocks/prix restent des données API et les documents actualisés restent récupérés par recherche. Le fine-tuning n’est pas une obligation si la baseline suffit.

## 15. Contrats et services communs

Créer des contrats versionnés pour :
- demande de chat ;
- réponse et références ;
- événements de progression factuelle ;
- demande d’outil ;
- action UI ;
- demande/validation d’approbation ;
- recommandations ;
- extraction ;
- prédiction.

Les identifiants utilisateur/organisation proviennent du backend authentifié. Les schémas refusent les propriétés inattendues lorsque pertinent.

Limiter la durée des tâches, le nombre d’outils et les sorties. Réserver les opérations lourdes aux jobs asynchrones et workers ; ne pas bloquer un endpoint FastAPI avec OCR/chargement de modèle.

Mémoire et action ledger persistants, audit des changements, observabilité par provider et par innovation, sans données sensibles dans les labels métriques.

Les documents d’architecture doivent distinguer exécution cloud, façade backend, exécution locale et frontend.

## 16. Tests de bout en bout exigés

A1–A3 :
création, état, droits, contrôle, disponibilité, correspondance, doublon événement et concurrence.

A4 :
éligibilité inviolable, cold start, baseline, split temporel et métriques.
Un article incompatible n’apparaît pas comme substitut.

A5 :
dossier nécessitant deux références, budget insuffisant, stock partagé, offre expirée et zéro double allocation.

A6 :
- document avec source vérifiable ;
- liste de commandes issue de la vraie API ;
- demande ambiguë ;
- refus d’accès ;
- texte documentaire contenant une fausse instruction ;
- ouverture d’une route autorisée et accusé frontend ;
- route/paramètre non autorisé refusé ;
- aucune écriture sans approbation requise.

Fallback :
- Azure timeout/429 contrôlés ;
- local prêt ;
- local non installé ;
- Llama sans capacités suffisantes ;
- droits refusés sans bascule de contournement ;
- cloud et local indisponibles ;
- mémoire préservée et aucune action répétée ;
- corpus local manquant ;
- reprise Azure après sonde ;
- modèle effectivement utilisé affiché.

A7 :
scan nécessitant OCR, valeur absente, unité incohérente, provenance et validation avant publication.

A8 :
baseline/backtest, séries nulles/intermittentes et faible historique.

A9 :
approval expirée, modification après approbation, rôle insuffisant, retry d’envoi et bascule pendant une action.

A10 :
baseline reproductible et comparaison si une expérience est menée.

Les tests qui simulent une panne utilisent des doubles contrôlés pour le transport, plus un vrai test du provider local lorsqu’il est installé. Ne pas provoquer de facture ou saturer Azure pour fabriquer un 429.

## 17. Ordre de réalisation et livraison

P0 : inspecter socle, contrats, Keycloak et données ; créer l’index innovations et les migrations utiles.
P1 : A1, A2 puis A3, avec parcours métier réel.
P2 : A4 baseline et A5 déterministe.
P3 : façade assistant, mémoire, outils, runtime local, navigation structurée et tests.
P4 : agent Foundry réellement versionné, déploiement dans le périmètre autorisé, test publié et fallback.
P5 : A7 et A9 ; A8 avec historique suffisant.
P6 : personnalisation avancée et A10 si gain attendu.

Des travaux indépendants peuvent avancer, mais ne pas déclarer un système de recommandation appris avec 30 fixtures comme validé pour la production.

Livrer :
- code, migrations, contrats et configuration ;
- dossiers A1–A10 documentés ;
- architecture et ADR ;
- guide Foundry et guide local ;
- registre de versions/capacités ;
- preuves et limites ;
- commandes de démarrage ;
- suivi de progression ;
- script de démonstration.

Une commande locale documentée démarre les composants disponibles, avec profils appropriés. Les ressources Azure restent explicitement configurées.

Démonstration :
créer une réparation, rendre une unité vendable, recevoir une proposition, demander à l’assistant de l’afficher, consulter ses preuves, préparer une proposition d’achat, ouvrir le brouillon, refuser puis approuver selon rôle, simuler Azure indisponible et continuer en local sans refaire l’action.

Retour final : réalisé et vérifié, implémenté non exécuté, bloqué, non développé et prochaines commandes. Ne t’arrête pas après un simple plan.

## Références techniques à vérifier à l’implémentation

- Microsoft Foundry, function calling : https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/function-calling
- Publication : https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/agent-applications
- Ollama, tool calling : https://docs.ollama.com/capabilities/tool-calling
- Ollama, sorties structurées : https://docs.ollama.com/capabilities/structured-outputs
- Modèle local candidat : https://ollama.com/library/llama3.1

Les versions et capacités sont à confirmer sur le compte et la machine réels. Ce prompt ne prétend pas avoir déjà déployé Foundry ou exécuté Llama.

