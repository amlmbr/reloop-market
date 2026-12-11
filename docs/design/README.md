# Conception visuelle : méthode, direction artistique et recette

Ce dossier décrit l'identité visuelle de ReLoop Market (plateforme B2B de pièces de réemploi pour l'automobile, l'aéronautique civile et la maintenance industrielle) et la méthode suivie pour l'appliquer. Cette méthode figurait dans une fiche de procédure de l'outil de développement ; elle est reprise ici pour que le dépôt soit lisible sans cet outil.

| Document | Contenu |
|---|---|
| [direction-artistique.md](direction-artistique.md) | palette ivoire / jade / menthe, effets (verre strié, reflets, dégradé thermique réservé à l'accueil), écrans, photographies, règles de réalisation |
| [recette-visuelle.md](recette-visuelle.md) | points de contrôle avant de valider une refonte visuelle |
| [reloop-art-direction.md](reloop-art-direction.md) | première tranche réalisée (accueil, carte produit, fiche produit, tableau Produits) |
| [../assets/README.md](../assets/README.md) | provenance, licences et crédits des photographies (obligatoires) |

## Méthode (huit étapes)
1. Identifier les applications (client, back-office), les composants partagés, les versions React Native / Expo, les dépendances et les contrats d'API réellement disponibles.
2. Lire les consignes locales et les documents de design ; repérer les écrans existants et prendre des captures de référence.
3. Réutiliser les composants et jetons du projet ; définir les changements par **tranche complète** : accueil, carte produit, fiche produit, tableau de gestion.
4. Appliquer la direction ivoire / jade / menthe ; réserver le dégradé thermique à l'accueil ; verre strié et reflets seulement en accents ; préserver la lisibilité des écrans de travail.
5. Intégrer des photographies **réelles** dont la représentation et les droits d'usage sont établis, avec leur provenance. Sans photo exacte autorisée, afficher une absence explicite.
6. Adapter la navigation : barre latérale réductible sur bureau, menu et barre inférieure sur téléphone, sans changer les destinations, les droits ni les parcours.
7. Transitions brèves, états de chargement et d'erreur, focus clavier, réduction des animations.
8. Exécuter les vérifications adaptées, examiner les captures du rendu réel, corriger puis documenter.

## Règles
- Catalogue : les références restent dans MongoDB ; quantités, contrôles et réservations restent dans leur service propriétaire (jamais dupliqués pour simplifier un écran).
- Prix, disponibilités, indicateurs et notifications viennent des services réels ; distinguer **zéro**, **absence de données** et **indisponibilité**.
- Préserver les identifiants produit, l'historique des commandes, l'archivage et les contrats ; ne migrer que si le besoin est établi.
- Distinguer **photo de l'exemplaire**, **photo du modèle exact** et **illustration de catégorie**. Une image générée par IA n'est pas une photographie réelle.
- Ne rien inventer : ni compatibilités, ni certifications, ni fournisseurs, ni avis, ni résultats métier.
- Un élément masqué dans l'interface ne remplace jamais un contrôle serveur (Keycloak, jetons, droits des API).
- Vérifier les effets et les solutions de repli sur chaque plateforme réellement ciblée ; une capture web mobile ne prouve pas un test natif.
- Séparer normes applicables, objectifs de performance et choix esthétiques : un dégradé ou une proportion de carte est un choix graphique, pas une norme.
- Rapporter : écrans et fichiers modifiés, sources des photos, commandes exécutées, résultats, captures, limites ; statuts « vérifié », « partiel », « non vérifié ».
