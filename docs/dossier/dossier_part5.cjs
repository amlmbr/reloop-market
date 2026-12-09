// Annexe F — mise à jour du 25 novembre au 8 décembre 2026 : assistants, gRPC, REST et GraphQL, plusieurs instances, Kubernetes, validation.
// Chaque affirmation renvoie à un ADR, à un test ou à un fichier de docs/evidence/.
const { p, h1n, h2, bullets, table, spacer } = require('./dossier_lib.cjs');

module.exports = () => [
  h1n('Annexe F — Mise à jour du 25 novembre au 8 décembre 2026'),
  p("Cette annexe complète les annexes D et E. Quand elle diffère d'un état daté plus tôt (gRPC absent, aucun dépôt Git, une seule instance), **c'est elle qui fait foi**."),

  h2('F.1 Assistants (25 novembre, ADR-016 à ADR-019)'),
  ...bullets([
    "**Assistant client**, séparé de l'assistant interne : l'identité est celle du jeton (aucun `customer_id` accepté), deux clients ne voient jamais les données de l'autre, aucun outil interne ; il prépare une demande ou une ligne de panier, il ne commande pas.",
    "**Assistant du personnel** : rapports à calcul déterministe (exports XLSX, CSV, JSON, Markdown), **réceptions de stock** idempotentes depuis un fichier (aucun double effet après une panne réelle du service Stock), reprise et états explicites.",
    "**Partiel ou non exécuté** : rapports planifiés (aucune identité de service créée dans Keycloak) ; Azure et OpenRouter jamais appelés (`NOT_CONFIGURED`), testés par des fournisseurs simulés ; le chemin réel est le modèle local.",
  ]),

  h2('F.2 Communication entre services et avec les écrans'),
  table(['Sujet', 'Réalisé', 'Limite'], [
    ['**gRPC** interne (ADR-021)', 'Réparations et Catalogue lisent le Stock ; contrat `.proto` ; jeton revalidé ; port non publié ; **TLS mutuel**, certificats renouvelés sans redémarrage, **révocation** d\'un client et **changement d\'autorité** sans coupure. Pour 40 produits : 78,9 ms en 40 appels REST contre 1,5 ms en un appel gRPC (gain dû surtout au regroupement). **Streaming serveur** : la prévision reçoit les mouvements de stock en un flux de paquets, avec contre-pression (387 mouvements : 8,6 ms contre 38,2 ms en REST paginé)', 'autorité locale de développement ; révocation manuelle ; REST interne sans TLS ; flux mesuré sur un petit volume'],
    ['**REST** (ADR-023)', 'Liens `_links`, `Location` sur les 201, `Deprecation` / `Sunset` ; une route dépréciée a été retirée (410), avant sa date annoncée', 'listes et ressources de l\'assistant sans `_links`'],
    ['**GraphQL**', 'DataLoaders pour la disponibilité et les pièces compatibles (un appel par page) ; accueil, catalogue, fiche, favoris et panier de la boutique', 'le stock reste propriété du service Stock : champ vide s\'il est injoignable, jamais zéro'],
  ], [2000, 5000, 2638]),

  h2('F.3 Idempotence avec envois simultanés et plusieurs instances'),
  p("Les **44 POST** du contrat sont chacun reliés à un test de rejeu et à un test d'envois simultanés. Défaut trouvé et corrigé : un double clic sur « accepter » une proposition de réparation **rendait au stock l'exemplaire que le premier envoi venait de réserver**. Avec **deux instances de chaque service** derrière un répartiteur (`docker-compose.replicas.yml`), les mêmes tests passent, les deux copies servent, sans réponse 5xx (`docs/evidence/deux-instances-20261208.txt`). L'assistant, seul à garder des tâches en mémoire, a été corrigé : signe de vie en base, annulation vue d'une instance à l'autre. Un test d'envois simultanés ne prouve pas l'absence de course."),

  h2('F.4 Kubernetes : registre de services (ADR-024)'),
  ...bullets([
    "`Service` et `EndpointSlice` forment le **registre**, les sondes décident qui y est inscrit, le DNS du cluster assure la découverte. Les noms sont ceux de Compose.",
    "Cluster `kind` : un plan de contrôle et **deux nœuds de travail**, deux copies de chaque service applicatif, PostgreSQL, MongoDB et Keycloak dans le cluster, ainsi que `insights` et le **pipeline de données** (Kafka, MinIO, relais outbox, Spark). **15 tests réussis** (`docs/evidence/kubernetes-20261208-pipeline.txt`) ; un événement de stock bas devient une alerte en 31 s.",
    "Vider un nœud donnait des réponses 503 (8 sur 111 appels) : la copie s'arrêtait avant d'être oubliée par le réseau. Un délai `preStop` de 5 s corrige : 0 échec sur 339 lectures en trois essais, puis 0 sur 156 avec le pipeline.",
    "**Limites** : trois nœuds qui sont trois conteneurs d'une même machine ; bases, Keycloak, Kafka, MinIO, Spark et autorité des certificats en un exemplaire ; observabilité et applications web hors cluster. Ce n'est pas une production.",
  ]),

  h2('F.5 Structure, identité, dépôt'),
  p("`auth-service` est une **façade** devant Keycloak (ADR-025) : aucun mot de passe, aucun jeton signé, aucune base. Le service d'inventaire s'appelle désormais `stock-service` ; un Dockerfile et un `.env.example` par service, migrations Alembic côté Python (ADR-022). Un **dépôt Git local** existe : un contrôle (secrets, types, tests rapides) s'exécute à chaque commit. Il n'y a **aucun dépôt distant** : le workflow GitHub n'a jamais tourné."),

  h2('F.6 Validation du 8 décembre'),
  table(['Niveau', 'Résultat'], [
    ['Statique, unitaires, contrats, JUnit', 'réussis (contrats : 55)'],
    ['Intégration', '**764 réussis, 4 échecs**, 15 ignorés (Kubernetes et deux instances, joués à part). Les 4 échecs : le poste s\'est mis en veille 18 minutes, les jetons ont expiré'],
    ['Après correction d\'un défaut à l\'arrêt de l\'assistant', 'assistant seul rejoué : 310 unitaires, **112 tests d\'intégration réussis** ; la campagne entière n\'a pas été relancée'],
    ['Après le streaming gRPC (fin de journée)', 'contrats 55, services **365 sur 365**, réparations **74 sur 74**, base **143 sur 143**. Intégration auth et assistant, données et navigateur **non rejoués**'],
    ['Données (Kafka, Spark, Delta)', '**39 sur 39**'],
    ['Navigateur', '**183 sur 183**'],
    ['Kubernetes, avec le pipeline de données', '**15 sur 15**'],
  ], [3600, 6038]),
  p("La recette métier A1–A10 (231 contrôles) date du 20 et du 23 novembre : elle n'a pas été rejouée depuis.", { size: 19 }),
  spacer(),
];
