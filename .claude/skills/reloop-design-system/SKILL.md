---
name: reloop-design-system
description: "Concevoir et refondre les interfaces ReLoop Market : identité jade, effets visuels, photos réelles, responsive, accessibilité et vérification du rendu."
---

# ReLoop Design System

## Résultat à produire

Appliquer une identité visuelle cohérente à ReLoop Market, plateforme B2B de pièces de réemploi pour l’automobile, l’aéronautique civile et la maintenance industrielle. Le jeu de données historique des machines à café ne définit pas le périmètre complet du produit.

Traiter ce skill comme une méthode de travail. Vérifier l’état actuel du code et les instructions du projet avant de modifier les interfaces.

## Ressources à lire

- Lire [la direction artistique](references/direction-artistique.md) pour la palette, les effets, les écrans, les photos et les règles de réalisation.
- Lire [la recette visuelle](references/recette.md) avant de valider une refonte.
- Utiliser [le modèle de manifest](assets/photo-manifest.csv) pour documenter les images effectivement retenues. Adapter ses colonnes au modèle d’assets du projet.

## Procédure

1. Identifier les applications client et back-office, les composants partagés, les versions React Native/Expo, les dépendances et les contrats API réellement disponibles.
2. Lire les consignes locales et les documents de design. Repérer les écrans existants et prendre des captures de référence.
3. Réutiliser les composants et jetons du projet. Définir les changements dans une tranche complète : accueil, carte produit, fiche produit et tableau de gestion.
4. Appliquer la direction ivoire/jade/menthe. Réserver le dégradé thermique à l’accueil ; utiliser verre strié et reflets comme accents. Préserver la lisibilité des écrans de travail.
5. Rechercher et intégrer des photographies réelles dont la représentation et les droits d’usage sont établis. Renseigner leur provenance. En l’absence de photo exacte autorisée, afficher une absence explicite.
6. Adapter la navigation : sidebar réductible sur bureau, burger et barre inférieure sur téléphone. Préserver les destinations, les droits et les parcours existants.
7. Implémenter des transitions brèves, les états de chargement et d’erreur, le focus clavier et la réduction des animations.
8. Exécuter les vérifications adaptées et examiner les captures du rendu réel. Corriger les défauts observés puis terminer la documentation.

## Règles métier et techniques

- Conserver les références catalogue dans MongoDB et les quantités, contrôles et réservations dans leur domaine propriétaire. Ne pas dupliquer le stock pour simplifier un écran.
- Lire les prix, disponibilités, indicateurs et notifications depuis les services réels. Distinguer zéro, absence de données et indisponibilité.
- Préserver les identifiants produit, l’historique des commandes, l’archivage et les contrats. N’effectuer une migration que si le besoin est établi.
- Distinguer photo de l’exemplaire, photo du modèle exact et illustration de catégorie. Une photo générée par IA n’est pas une photographie réelle.
- Ne pas inventer de compatibilités, certifications, fournisseurs, avis ou résultats métier.
- Préserver les contrôles Keycloak/JWT et les autorisations des API. Un élément masqué dans l’interface ne remplace pas un contrôle serveur.
- Vérifier les effets et solutions de repli sur chaque plateforme réellement ciblée. Ne pas annoncer un test natif sur la seule base d’une capture web mobile.
- Utiliser les dépôts de référence pour comprendre une méthode. Vérifier leur licence avant toute réutilisation de code ou d’assets ; documenter les emprunts.
- Exécuter seulement les modifications et tests autorisés. Préserver les données existantes ; isoler les données de recette.

## Vérification et compte rendu

Rapporter les écrans et fichiers modifiés, les sources des photos, les commandes exécutées, les résultats, les captures et les limites. Utiliser les statuts « vérifié », « partiel » et « non vérifié » selon les preuves.

Séparer normes applicables, objectifs de performance et choix esthétiques. Une proportion de carte ou un dégradé est un choix graphique ; aucune quantité de tests ne suffit à certifier toutes les bonnes pratiques.

Ne pas déclarer une fonctionnalité ou un audit réalisé quand seuls le code, un scénario simulé ou une ancienne preuve ont été examinés.
