# ADR-014 — Descripteurs commerciaux du catalogue, tableau Produits et film d'accueil

- **Statut** : accepté et implémenté le 2026-11-20. Complète [ADR-002](ADR-002-mongodb-catalog.md) (MongoDB pour le catalogue).
- **Contexte** : ReLoop est multisectoriel (automobile, aéronautique civile, industrie) mais le modèle de référence ne portait ni secteur, ni famille d'équipement, ni marque, ni référence fabricant : le secteur n'était repérable que par les `tags`. Le back-office listait les produits en cartes sans disponibilité ni détail ; l'accueil n'avait pas de film de présentation.

## Décision
1. **Quatre champs facultatifs** sur la référence (`sector`, `equipment_family`, `brand`, `manufacturer_ref`), ajoutés au validateur MongoDB (qui garde `additionalProperties: false`), au contrat GraphQL (rétrocompatible : champs nullables, nouveaux filtres et tri) et aux index. Une référence ancienne reste valide (`null` = « Non renseigné »).
2. **La disponibilité n'est pas copiée** dans le catalogue : le tableau la lit dans le service Stock (`/v1/availability`) et affiche l'heure de lecture ; le catalogue ne stocke aucun stock (règle d'AGENTS.md conservée).
3. **Recherche par référence** : préfixe sur le SKU et la référence fabricant, sans casse, combiné à l'index texte (nom, description) dans un `$or` (toutes les clauses sont indexées).
4. **Tableau Produits** (bureau) et cartes (téléphone) sur la même route, avec les mêmes `testID` que l'ancienne page pour ne pas casser les tests existants ; filtres, tri et pagination restent exécutés par l'API.
5. **Visuels** : pas de photographies inventées ; illustrations générées, étiquetées « illustration » dans les données (`isPlaceholder`) et à l'écran.
6. **Film d'accueil** : MP4 reçu (remux sans ré-encodage) + WebM de secours + affiche + sous-titres VTT alignés, composant web sans nouvelle dépendance (élément `<video>` natif, `<track kind="captions">`), chargement différé, lecture à l'initiative de l'utilisateur ; composant natif de repli (transcription + lien) car aucun module vidéo n'est installé.

## Alternatives écartées
| Option | Raison |
|---|---|
| Stocker la disponibilité dans le document produit | deviendrait un second « disponible » stocké (interdit : un seul propriétaire, Stock) |
| Retirer `additionalProperties: false` pour tolérer de nouveaux champs | perdrait la protection de la collection contre les écritures hors schéma |
| Remplacer l'index texte par un index sur le SKU | l'index texte (nom, description) est une exigence du sujet (M-8) |
| Installer `expo-video` | non nécessaire pour la cible web vérifiée ; la lecture native resterait non testée (aucun appareil) |
| Lecture automatique muette | l'exigence prévoit la lecture avec voix à l'initiative de l'utilisateur ; aucune lecture automatique n'est donc retenue |

## Conséquences
- **Positif** : le même modèle décrit plusieurs secteurs ; les filtres secteur fonctionnent côté client et back-office ; le tableau relie catalogue (Mongo) et Stock (PostgreSQL) sans les mélanger.
- **Limites** : brand/famille sont des **données de démonstration fictives** (aucune marque réelle) ; le rattrapage du jeu de démonstration ne modifie pas les références créées à la main ; la suppression de brouillon reste **refusée par précaution** tant que `orders-service` n'est pas relié ; la version native du film n'est pas implémentée ; résolution du film 720p.
- **Vérification** : `tests/integration/services/test_catalog_descriptors.py` (2), `tests/e2e/specs/{admin-products,customer-catalog-products,customer-home-video}.spec.ts` (7 + 4 + 6), tests unitaires du catalogue (30).
