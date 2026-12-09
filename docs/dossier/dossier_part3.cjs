// Annexe D — mise à jour du 20 novembre 2026 : gateway NGINX, catalogue et tableau Produits, film d'accueil, reproductibilité, recette. Chaque affirmation renvoie à une preuve de docs/evidence/.
const { p, h1n, h2, bullets, table, spacer } = require('./dossier_lib.cjs');

module.exports = () => [
  h1n('Annexe D — Mise à jour du 20 novembre 2026'),
  p("Cette annexe complète le dossier : **ce qui a changé depuis le 6 novembre**, avec le statut réel de chaque élément. Les preuves sont dans `docs/evidence/migration-nginx-20261120/` et `docs/evidence/cloture-20261120/`."),

  h2('D.1 Gateway : de Spring Cloud Gateway à NGINX Open Source'),
  ...bullets([
    "**NGINX 1.28.3** (image épinglée avec le module OpenTelemetry) devient l'unique entrée publique des API (port 18081, inchangé). Le jeton Keycloak est vérifié par **auth_request** auprès d'un petit service interne, **gateway-auth-service** (FastAPI et PyJWT). Le module commercial `auth_jwt` n'est pas utilisé (ADR-013).",
    "**Séparation des rôles** : Keycloak émet les jetons ; le validateur établit l'authenticité d'un jeton ; les services métier décident des droits sur l'action et sur l'objet (et revalident toujours le jeton).",
    "**Limitation d'appels** par identité vérifiée (20 appels/s, rafale 60 : mêmes valeurs qu'avant) : `limit_req` s'exécute avant `auth_request`, la limite est donc posée après une redirection interne. **Échec fermé** : validateur indisponible = 503 contrôlé, jamais un accès.",
    "**Retour arrière** vers l'ancienne gateway Spring : exécuté (21 s à l'aller, 9 s au retour). **Surcoût mesuré** : ≈ 3,7 ms (p50 12,8 ms via la gateway contre 9,0 ms en direct ; l'ancienne gateway ajoutait ≈ 17 ms).",
  ]),

  h2('D.2 Catalogue : un modèle multisectoriel et un tableau Produits'),
  ...bullets([
    "Quatre champs **facultatifs** sur la référence : secteur (automobile, aéronautique civile, industrie), famille d'équipement, marque, référence fabricant. Contrat GraphQL rétrocompatible, validateur MongoDB et index étendus (ADR-014). Le catalogue reste propriétaire des références ; la **disponibilité est lue auprès du service Stock**, jamais copiée.",
    "**Back-office** : tableau Produits (bureau) / cartes (téléphone) : vignette, référence, nom, catégorie, secteur, prix, disponibilité, statut ; recherche par nom, référence et description ; filtres catégorie, secteur, statut ; tri ; pagination ; détail (attributs, compatibilités avec source) ; formulaire avec validation ; archivage (historique conservé). **Suppression d'un brouillon : toujours refusée par précaution** tant que la vérification « jamais commandé » n'est pas reliée à `orders-service`.",
    "**Front-office** : filtre par secteur, cartes illustrées, fiche avec identité de la référence et compatibilités **sourcées**. Les visuels ont été remplacés le 23 novembre par des **photographies réelles de famille de pièces**, légendées, ou « Photo indisponible » (annexe E.1).",
  ]),

  h2("D.3 Film d'accueil"),
  p("Le film de 30 s fourni (voix française, vérifiée par transcription) est intégré à l'accueil : affiche légère, lecture à l'initiative de l'utilisateur (donc avec la voix), chargement différé, pause et fermeture au clavier, sous-titres français alignés sur le média final, transcription, message d'erreur et accès au catalogue pendant le chargement. **Limites** : 720p reçu (1080p demandé) ; visuels surtout automobiles ; lecture native iOS/Android non implémentée ni testée ; le film est une présentation, pas une preuve technique."),

  h2('D.4 Reproductibilité et fiabilité des tests'),
  ...bullets([
    "**Test d'expiration de jeton** : l'échec venait de l'écart d'horloge entre Windows et la machine virtuelle Docker (le test lisait `exp` avec l'horloge de l'hôte) ; le test suit désormais l'horloge de Keycloak, vérifie qu'un jeton valide est accepté puis que le même jeton expiré est refusé.",
    "**Pipeline CI** exécuté dans un dossier neuf : il a révélé deux conflits de dépendances Python qui auraient fait échouer une installation propre (`jsonschema`, `python-dotenv`) et une erreur de syntaxe YAML introduite dans le pipeline ; les trois sont corrigés. Le pipeline n'a toujours **jamais tourné sur GitHub** (projet non publié, aucun dépôt Git).",
    "**Disponibilité** : aucune haute disponibilité n'est revendiquée ; les pannes provoquées et les reprises observées sont décrites dans `docs/architecture/disponibilite-et-pannes.md`.",
  ]),

  h2('D.5 Ce qui restait prévu ou absent au 20 novembre'),
  table(['Sujet', 'Statut'], [
    ['gRPC, MCP', 'gRPC réalisé le 7 décembre (annexe F.2) ; MCP absent'],
    ['Azure / Foundry', '`NOT_CONFIGURED`, jamais exécuté ; Llama local testé'],
    ['A7 (extraction de fiches)', 'prévue, non implémentée'],
    ['A10 (fine-tuning)', 'réalisé sur données synthétiques le 9 décembre (Colab) ; mesures automatiques'],
    ['Pseudonymisation du lac', 'implémentée le 24 novembre (annexe E.4) : codes dès staging, clé hors du dépôt ; raw conservée brute'],
    ['Alerte « panier abandonné »', 'absente (le panier n\'existe que dans le navigateur)'],
    ['Alerte de remplissage > 90 %', 'signalée à l\'écran, pas calculée par Spark en flux'],
    ['PDF du dossier', 'régénéré le 24 novembre avec Microsoft Word (sommaire mis à jour, pagination relevée)'],
  ], [3800, 5838]),
  spacer(),
];
