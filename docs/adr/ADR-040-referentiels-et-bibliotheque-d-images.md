# ADR-040 : référentiels métier et bibliothèque d'images partagée

Date : 2026-12-16. Statut : appliqué.

## Contexte
Secteurs et catégories étaient des énumérations écrites dans le code (contrat GraphQL, schéma MongoDB, interfaces, assistant). Chaque photo appartenait à une fiche ; la même image envoyée pour deux produits créait deux fichiers, et la retirer supprimait le fichier.

## Décision
- **Référentiels en base** (`referentials` : secteurs, catégories, natures), amorcés par le service, modifiables par l'administration. Dans le contrat GraphQL, `Category`, `Sector` et `Nature` deviennent des scalaires : les requêtes existantes (littéraux ou chaînes) restent valides. Le schéma MongoDB ne contrôle plus que la forme du code ; le service vérifie l'existence et l'activation.
- **Bibliothèque** (`media`) : une image est identifiée par l'empreinte de son contenu réencodé ; l'associer à une fiche recopie ses métadonnées et garde le lien `library_id`. Retirer une association ne supprime rien ; la suppression est refusée tant qu'un produit l'affiche. Les images du jeu de démonstration restent des fichiers statiques, indexées au réensemencement.
- **Choix humains préservés** : `images_curated` empêche le réensemencement de réécrire une fiche dont les images ont été choisies.

## Conséquences
- Changement de comportement : retirer une photo envoyée ne supprime plus son fichier.
- Une écriture **directe en base** avec une catégorie ou un secteur inexistant mais bien formé n'est plus refusée par MongoDB : la garantie d'existence est portée par le service seul.
- Les catégories ajoutées n'ont pas d'attributs obligatoires et ne sont pas appariées par les réparations (contrainte SQL inchangée).
- Voir aussi [positionnement et B2B](../architecture/positionnement-et-b2b.md).
