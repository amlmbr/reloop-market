# Recette d’une refonte ReLoop

## Avant et après
- Identifier la version du code et la pile réellement exécutée.
- Comparer les mêmes pages, données et largeurs.
- Capturer accueil, catalogue, fiche produit, réparation, tableau Produits et tableau de bord lorsque modifiés.
- Documenter les effets web et les alternatives natives.

## Fonctionnement
- Vérifier recherche, filtres, tri, pagination, formulaire et mutations autorisées.
- Vérifier chargement, service indisponible, résultat vide et erreur avec saisie conservée.
- Vérifier navigation, retour, liens filtrés et conservation des paramètres.
- Vérifier les parcours métier concernés par un composant partagé, dont commande et réparation.
- Rejouer les suites client et back-office pertinentes quand la coque commune change.

## Composition
- Examiner les largeurs 320, 390, 768, 1440 et 1920 pixels CSS sur les écrans représentatifs.
- Vérifier la hiérarchie, les alignements, la densité et l’absence de chevauchement.
- Préserver le ratio natif des objets ; utiliser 4:3 comme cadre de catalogue et 16:9 pour la vidéo si adaptés.
- Vérifier les menus réduits, infobulles et actions fixes ; réserver la place de la navigation mobile.
- Préserver des tableaux, prix et champs lisibles sur des surfaces stables.

## Photographies
- Examiner objet, modèle, référence et représentation annoncée.
- Retrouver source, auteur, licence ou autorisation et attribution.
- Vérifier manifest, chemins, variantes et affichage en cas de ressource manquante.
- Ne pas confondre photographie d’un modèle et preuve d’état d’un exemplaire.
- Ne pas utiliser une référence différente comme substitut silencieux.

## Accessibilité
- Mesurer les contrastes, y compris le fond réellement composé.
- Tester clavier, focus, dialogues, burger, retour du focus et annonces pertinentes.
- Vérifier labels, erreurs, alternatives des images et statuts indépendants de la couleur.
- Vérifier zoom, réagencement, cibles tactiles et préférences de mouvement.
- Compléter les outils automatisés par une vérification manuelle ; noter tout lecteur d’écran non essayé.
- Pour une vidéo avec voix, vérifier sous-titres et transcription, puis les besoins d’audiodescription selon le contenu.
- Ne pas annoncer une conformité WCAG complète sans audit du périmètre complet requis.

## Performance
- Utiliser un même protocole avant et après ; noter appareil, navigateur, réseau, cache et outil.
- Mesurer le poids des images, le chargement principal et la stabilité.
- Vérifier que les effets ne ralentissent pas les interactions et que la vidéo se charge à la demande.
- Distinguer mesures de laboratoire et données terrain. Les objectifs de la direction artistique restent à vérifier.
- Vérifier les effets désactivés et les solutions de repli.

## Sortie attendue
Fournir une matrice avec « critère — méthode — preuve — résultat — correction restante ». Conserver les logs et captures utiles dans la documentation du projet. Ne pas attribuer de résultat aux plateformes non exécutées.
