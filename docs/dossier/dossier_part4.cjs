// Annexe E — mise à jour des 23 et 24 novembre 2026 : refonte visuelle (1re tranche), assistant, validation globale, pseudonymisation, Keycloak après recréation, Git et CI distante.
// Chaque affirmation renvoie à docs/evidence/validation-20261123/ ou design-20261123/.
const { p, h1n, h2, bullets, table, spacer } = require('./dossier_lib.cjs');

module.exports = () => [
  h1n('Annexe E — Mise à jour des 23 et 24 novembre 2026'),
  p("Cette annexe complète l'annexe D : refonte visuelle de quatre écrans, correction de deux défauts de l'assistant, **validation globale rejouée sur le code final**, pseudonymisation du lac, contrôle de Keycloak après sa recréation et état de la CI distante. Preuves : `docs/evidence/design-20261123/` et `docs/evidence/validation-20261123/` (rapport : `RAPPORT.md`)."),

  h2('E.1 Refonte visuelle : accueil, cartes, fiche produit, tableau Produits'),
  ...bullets([
    "**Direction artistique** (ivoire, jade, menthe ; dégradé thermique réservé à l'accueil ; verre strié autour du film ; trame technique derrière les secteurs) : `docs/design/reloop-art-direction.md`. Effets en CSS statique, repli opaque en contraste forcé.",
    "**Photographies réelles** (Wikimedia Commons, 10 images, licences CC0, CC BY, CC BY-SA ou domaine public), manifeste, crédit et lien d'origine affichés avec chaque photo (`docs/assets/`). **Toutes de niveau « famille de pièces »** : aucune ne montre l'exemplaire vendu ni le modèle exact ; « Photo illustrative » ou « Photo indisponible » (24 références sur 47). Aucune image générée.",
    "**Mesures de laboratoire** : contraste ≥ 10:1 sur quatre éléments mesurés ; axe-core (WCAG A/AA automatisable) sans violation après correction de trois défauts ; aucune cible < 24 px ; LCP 530–830 ms, CLS ≤ 0,012 ; INP non mesuré. **Non vérifié** : lecteur d'écran, mobile natif, Firefox et Safari, thème sombre des autres écrans.",
  ]),

  h2("E.2 Assistant : deux défauts établis et corrigés"),
  ...bullets([
    "**Génération sans plafond** : le modèle local entrait par moments en boucle (3 650 jetons en 2 min 50 s). Plafond de 800 jetons ; **une réponse arrêtée au plafond est détectée**, terminée par « […] » et signalée, jamais présentée comme complète.",
    "**Question de procédure jamais routée vers les documents** : pour une question purement procédurale, seul l'outil documentaire est exposé ; une demande mixte ou ambiguë garde tous les outils. Droits et protections contre les injections vérifiés (13 tests d'intégration dédiés).",
  ]),

  h2('E.3 Validation globale sur le code final'),
  p("Chaque niveau a été exécuté séquentiellement sur la même pile reconstruite ; aucune passe complète n'est remplacée par l'addition de résultats de versions différentes. Les relances sont expliquées dans `validation-20261123/RAPPORT.md`."),
  table(['Niveau', 'Résultat', 'Remarque'], [
    ['Intégration (12 étapes)', '**575/575** (23 nov.) puis **575/575** (24 nov., après la pseudonymisation et la recréation de Keycloak ; 0 test ignoré)', 'passe du 24 nov. : 574/575 une première fois (test de l\'assistant : le modèle envoyait « 3000 » en texte, lecture tolérante ajoutée), puis environnement réparé (E.7)'],
    ['Navigateur (e2e)', '**168/168** (23 nov., 2e passe) puis **168/168** (24 nov., code final)', '1re passe 167/168 : un test d\'animation a expiré sous charge, rejoué en entier'],
    ['Recette métier A1–A10 + transversal', '**231/231**', 'A7 et A10 vérifient l\'absence de ces fonctions'],
    ['Temps réel et Lakehouse', '**39/39** après la pseudonymisation (32 + 7 nouveaux)', '1re passe 31/32 : défaut du test d\'arrêt de Kafka (numéro de commande réutilisé), corrigé'],
    ['Démarrage isolé depuis le README', '**vérifié** sur une copie vierge, volumes propres, certificat d\'entreprise fourni : 22 conteneurs, 213 tests bases/authentification, 37 scénarios boutique', '1er essai échoué (proxy TLS, code de sortie 0 malgré l\'échec : corrigé) ; jamais essayé sur une autre machine'],
    ['CI, sauvegarde, SQL', 'job `fast` local vert ; restauration à empreintes identiques ; EXPLAIN régénéré', 'la CI n\'a jamais tourné sur GitHub (E.6)'],
  ], [2700, 3700, 3238]),

  h2('E.4 Pseudonymisation du lac (consigne du sujet) et distinction avec l\'anonymisation'),
  p("**Exigence** (Projet_final_Market, volet 2) : « remplacez l'email du client par un code dès la zone staging ». **Mécanisme** (ADR-015) : empreinte **HMAC-SHA256** à clé secrète, déterministe, appliquée à l'entrée de staging ; `customer_id` devient `customer_code` (staging, curated), toute clé ou tout texte ressemblant à une adresse est remplacé par son code, la **quarantaine** aussi. Un même client garde le même code : « clients distincts par jour » et « commandes par client » restent calculables. **Clé** : générée localement dans `.env` (jamais dans le dépôt, absente de l'image, jamais journalisée, fichier secret accepté) ; **sans clé, le pipeline refuse de démarrer**. La zone raw reste la copie brute à accès restreint."),
  ...bullets([
    "**Démonstration** avec deux clients fictifs identifiables (identifiants 9 000 001 et 9 000 002, adresses en `.invalid`) publiés dans Kafka puis suivis dans toutes les zones : raw conserve la copie brute ; staging, curated et quarantaine ne contiennent ni adresse, ni identifiant, ni champ personnel ; le code attendu, recalculé avec la clé, est retrouvé ; deux commandes du même client partagent le code ; les totaux sont intacts. Balayage du lac : 0 adresse en staging, curated et quarantaine ; raw = staging + quarantaine (25 418 lignes).",
    "**Zones et traitements en aval vérifiés** : batch de réconciliation (clients distincts par code), consumption (aucune colonne client), insights-service (agrégats PostgreSQL sans client), contrat d'événement (section `x-lake`), catalogue de données régénéré, 39 tests du niveau « données » verts.",
    "**Pseudonymisation n'est pas anonymisation** : qui détient la clé et la table des clients peut recalculer les codes et ré-identifier (`scripts/pseudonym_reidentify.py`, testé avec la bonne et une mauvaise clé) ; ces données restent personnelles au sens du RGPD. Les agrégats de consumption ne portent aucun identifiant mais ne sont pas déclarés anonymes (petits effectifs par minute). **Limites** : raw non pseudonymisée, pas de chiffrement au repos ni d'accès distinct sur raw, clé non sauvegardée hors du poste, rotation = reconstruction complète.",
  ]),

  h2('E.5 Keycloak après sa recréation'),
  p("Le conteneur Keycloak a été recréé le 23 novembre (un essai de démarrage isolé avait agi sur la pile principale avec un mauvais nom de projet ; la base Keycloak et ses volumes n'ont pas été touchés). `scripts/keycloak_compare.py` lit la configuration **active** par l'API d'administration et la compare au fichier **versionné** (`reloop-realm.json`) : réglages du realm (durées de jeton 900 s, SSL, inscription), 7 rôles, 5 clients (flux, PKCE, redirections, origines, portées, **mappers d'audience**), utilisateurs et rôles, comptes de service. Résultat : **0 divergence de sécurité**, 22 valeurs par défaut de Keycloak non fixées dans le fichier (non divergentes), un compte local `moubarak` sans aucun rôle hors fichier, aucun compte privilégié inattendu."),
  ...bullets([
    "**Avant l'incident** : intégration 575/575 (Keycloak, jetons, expiration, audiences, droits par objet, appels entre services), e2e 167/168 puis recette A1–A10 231/231, données 32/32.",
    "**Après l'incident** : fumée de connexion (6/6), e2e complet 168/168 (connexions et rôles par l'interface), données 39/39, puis 575/575 en intégration complète rejouée (expiration du jeton, audiences, droits par objet, appels de service à service) et 168/168 en e2e sur le code final.",
  ]),

  h2('E.6 Git, GitHub et exécution de la CI distante (état au 24 novembre)'),
  p("**Aucun dépôt Git n'existe** (ni dans le projet ni dans ses parents) et **aucun accès GitHub n'est utilisable** depuis ce poste (pas de CLI `gh`, pas d'identifiants GitHub, aucun dépôt enregistré dans GitHub Desktop). La CI distante n'a donc **pas** été exécutée ; aucun dépôt n'a été créé ni publié. Préparé : workflow `ci.yml` sans aucun secret, validé par actionlint (0 erreur) et par le rejeu local du job `fast` (218 s) ; répétition à blanc d'un premier commit dans une copie jetable (1 292 fichiers, aucun fichier sensible suivi, aucune valeur secrète retrouvée) ; procédure dans `docs/runbooks/ci-github.md`. **Prérequis restant** : un compte GitHub pouvant créer un dépôt **privé** et une authentification saisie par l'équipe. Point d'attention : `http.sslverify=false` est défini dans la configuration Git globale ; à remplacer par `http.sslCAInfo` avant tout push."),
  h2('E.7 Incidents d\'environnement (aucun n\'est un défaut du produit)'),
  ...bullets([
    "**Windows réserve des plages de ports après un redémarrage** : MongoDB (57017) et Ollama (11434) n'ont plus pu s'y lier ; ports changés dans `.env` (58017 ; Ollama sur 11600). **la commande docker logs --since ne renvoie rien** pour les conteneurs démarrés avant un redémarrage de Docker : 5 tests de la passerelle échouaient, résolu en recréant les services sans état (volumes intacts). Avec Ollama arrêté, 28 tests de l'assistant sont **ignorés** : une passe avec des tests ignorés n'est pas une passe complète (conservée à part, `27a-…`). Procédures dans le README (Dépannage).",
  ]),
  spacer(),
];
