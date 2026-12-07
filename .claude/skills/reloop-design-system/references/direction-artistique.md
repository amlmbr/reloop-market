## 7. Direction graphique distinctive, photographie et bonnes pratiques

### 7.1. Diagnostic avant modification

Inspecte les composants partagés, les écrans et les dépendances réellement installées. Capture l’accueil, le catalogue, une fiche produit, un dossier de réparation et le tableau de bord avant modification. Repère les contrastes insuffisants, les photos répétées sans lien avec les références, les mises en page trop uniformes et les ruptures entre écrans.

Ne déclare jamais que « toutes les normes sont respectées » à partir du nombre de tests réussis. Sépare conformité au sujet Market, qualité technique, accessibilité, performances et appréciation visuelle. Donne une preuve et un périmètre pour chaque conclusion. Un audit automatisé seul ne constitue pas un audit complet d’accessibilité.

Le résultat doit exprimer le réemploi, les matières et la précision technique de ReLoop. Les effets cités dans l’image de référence sont des pistes graphiques. Ils ne constituent pas des normes ni une liste de 22 effets à cumuler.

### 7.2. Identité artistique et répartition des effets

Construis une composition reconnaissable : ivoire et jade profond comme base, menthe pour les surfaces secondaires et quelques accents thermiques ambre/corail. Les couleurs d’alerte gardent leur signification et leur libellé. Les teintes initiales doivent être ajustées après mesure des contrastes.

| Traitement | Emplacement | Rendu recherché | Limite d’usage |
|---|---|---|---|
| Thermal gradients | Zone d’introduction de l’accueil et une section de présentation | Dégradé organique jade, menthe et ambre évoquant la matière et la remise en circulation | Aucun usage décoratif qui puisse être confondu avec un niveau de stock, une température réelle ou une alerte |
| Fluted glass, verre strié | Un panneau éditorial de l’accueil ou le cadre du lecteur vidéo | Stries verticales légères, transparence modérée et profondeur | Texte et commandes sur une surface dont le contraste reste stable ; alternative opaque |
| Water caustics, reflets lumineux | Un fond décoratif localisé de l’accueil | Reflets doux et peu contrastés ; version statique par défaut | Aucun reflet au-dessus des références, prix, tableaux, formulaires ou photos techniques |
| Blueprint grid | Présentation des secteurs ou fond d’une section de traçabilité | Trame technique discrète inspirée d’un plan industriel | Aucun trait décoratif présenté comme une mesure ou un dessin technique réel |
| Photographie réelle | Catalogue, fiche produit, modèles d’équipements | Matière et détails de l’objet visibles, cadrage cohérent | Correspondance et provenance vérifiables, selon la section 7.5 |

Le dégradé constitue l’effet principal de l’accueil. Le verre et les reflets sont des accents. Préserve des zones calmes et un contraste visuel entre l’accueil éditorial et les outils de travail.

### 7.3. Front-office

- Accueil avec un titre lié au besoin métier, une photo réelle de pièce ou d’équipement, la vidéo et un accès direct au catalogue.
- Composition éditoriale adaptée aux contenus : grande photo, détails de matière et petites légendes techniques réelles. Évite la répétition d’une même grille de cartes dans toutes les sections.
- Entrées par secteur : automobile, aéronautique civile et maintenance industrielle, alimentées par le catalogue disponible. N’invente pas de références ou de certifications pour remplir la page.
- Catalogue avec images nettes, références, prix, disponibilité et compatibilité documentée ; filtres faciles à modifier.
- Fiche produit avec galerie, zoom accessible, caractéristiques structurées et distinction entre référence et exemplaire physique.
- Parcours de réparation conservé en étapes, avec le même langage visuel et des informations métier exactes.
- Les recommandations montrent leurs raisons effectives. Un score fondé sur des règles conserve cette qualification.

### 7.4. Back-office et navigation

Le back-office reprend la palette, la typographie et la qualité des composants du front-office avec des surfaces opaques propices à la lecture des tableaux et graphiques.

- Barre latérale jade : hiérarchie claire, groupes espacés, icônes homogènes, indicateur actif et réduction en rail avec infobulles au clavier.
- En-tête compact : fil d’Ariane, recherche fonctionnelle, notifications réelles et menu de compte.
- Tableau de bord : alignements précis, chiffres lisibles, période et fraîcheur compréhensibles, graphiques avec unités, légendes et accès aux données utiles.
- Tableau Produits : densité adaptée au travail, en-têtes explicites, filtres actifs visibles, tri annoncé et actions identifiables.
- Chat interne : réponses, sources, horodatage des lectures opérationnelles et actions autorisées. Une action de navigation réutilise une destination validée par l’application et les droits du compte.
- Téléphone : burger accessible, navigation inférieure des destinations prioritaires et adaptation des tables en cartes ou défilement local explicite.
- Aucun chiffre, bouton, graphique ou notification décoratif présenté comme fonctionnel.

### 7.5. Remplacer les illustrations génériques par des photographies réelles

Fais l’inventaire des images et de leurs usages. Remplace les images produits génériques, répétées ou générées par des photos réellement prises des objets lorsque des sources adaptées et réutilisables existent. Une image photoréaliste produite par IA reste une image générée et ne satisfait pas cette demande de photographie réelle.

Privilégie les photos fournies par le projet, les fabricants ou fournisseurs avec autorisation de réutilisation, puis les sources dont la licence permet l’usage prévu. Vérifie la licence sur la page source : un résultat de recherche d’images ne donne pas à lui seul un droit de réutilisation. Conserve les crédits nécessaires. Ne supprime aucun filigrane.

Pour chaque photo, conserve au minimum : identifiant d’asset, référence produit ou exemplaire concerné, type de représentation, URL source, auteur ou fournisseur, licence ou autorisation, attribution requise, date de récupération et chemin local. Ajoute les dimensions et les variantes optimisées utiles.

Distingue trois niveaux :

1. Photo de l’exemplaire réel : liée à son identifiant et à sa provenance.
2. Photo du modèle ou de la référence exacte : libellé « Photo du modèle — état de l’exemplaire à consulter » lorsque nécessaire.
3. Photo illustrative d’une famille : identifiée comme illustration et utilisée dans les catégories ou contenus éditoriaux ; elle ne doit pas faire croire qu’elle montre la pièce vendue.

Vérifie visuellement les formes, connecteurs, marquages et références. Une photo d’un autre modèle ne prouve aucune compatibilité. Si aucune photo exacte autorisée n’est disponible, conserve un emplacement explicite « Photo indisponible » et documente ce qui manque. N’attribue pas une photo d’une autre référence pour masquer cette absence.

Prépare un manifest d’assets et une table avant/après. Fais le remplacement dans les composants et les données de démonstration concernés, sans écraser les contenus métier réels ou les images déposées par les utilisateurs. Les photos de références restent rattachées au catalogue MongoDB ; les photos d’exemplaires restent rattachées au domaine qui les possède. Le stockage des fichiers peut être un stockage objet, avec métadonnées et accès appropriés.

Produis des tailles adaptées au rendu, utilise AVIF/WebP avec solution de repli selon les outils disponibles, réserve les dimensions, charge les images hors écran à la demande et traite séparément l’image principale visible dès l’arrivée. Les photos des objets utilisent un cadrage qui préserve leur forme et leurs proportions. Les recadrages d’ambiance restent distincts des vues techniques.

### 7.6. Ratios, typographie et accessibilité

Établis et documente des règles partagées. Les ratios graphiques proposés sont des choix de design, pas des obligations normatives.

- Espacement : échelle cohérente fondée sur 4 et 8 unités, adaptée aux composants existants.
- Typographie : deux familles au maximum, licences vérifiées, hiérarchie stable et chiffres tabulaires pour les montants lorsque disponibles. Vise un texte courant confortable autour de 16 px en web, puis vérifie zoom et affichage réel.
- Images : cartes catalogue en 4:3 et vidéo en 16:9 comme choix de départ ; galerie technique adaptée à l’objet avec maintien du ratio natif. Aucune déformation pour remplir un cadre.
- Texte : mesure les contrastes à au moins 4,5:1 pour le texte courant et 3:1 pour les grands textes au sens WCAG. Vérifie le fond réellement composé, notamment avec transparence et dégradés.
- Contrôles : vérifie la taille minimale de cible de 24 × 24 pixels CSS ou les exceptions d’espacement de WCAG 2.2 ; vise 44 × 44 pour le confort des commandes tactiles principales.
- Clavier : ordre logique, focus visible, piège de focus évité, fermeture et restitution du focus des menus, tiroirs et dialogues.
- Formulaires : labels, champs obligatoires identifiés, erreur associée au champ, saisie conservée, annonces pertinentes et étape courante explicite.
- Contenus : alternatives textuelles adaptées aux photos informatives ; éléments décoratifs ignorés par les technologies d’assistance ; aucun statut communiqué par la couleur seule.
- Mise en page : teste les petites largeurs, le zoom à 200 % et le réagencement à 320 pixels CSS, en traitant explicitement les exceptions pertinentes pour les tableaux de données.
- Vidéo préenregistrée avec voix : sous-titres synchronisés et transcription ; vérifie aussi le besoin d’audiodescription selon les informations visuelles absentes de la narration. Une transcription seule ne remplace pas systématiquement les sous-titres.

Indique les critères WCAG réellement évalués, les méthodes et les limites. N’annonce pas une conformité WCAG complète à partir de ce seul sous-ensemble.

### 7.7. Animations et performances

Réutilise d’abord les bibliothèques installées et compatibles avec Expo/React Native. Documente les effets réservés au web et les alternatives natives.

- Durées de départ : 140–180 ms pour les petits contrôles, 220–280 ms pour les panneaux, à ajuster après essai.
- Anime principalement opacité et transformation. Les sélections, l’ouverture du menu, le récapitulatif et les confirmations doivent aider à comprendre l’action.
- Au premier affichage, arrivée discrète des blocs. Une actualisation des API ne rejoue pas l’animation et conserve la stabilité du graphique.
- Aucun défilement détourné, son automatique, flash, curseur imposé ou effet bloquant la lecture.
- Préférence de mouvement réduit : supprime déplacements, parallaxe, reflets animés et défilements décoratifs ; conserve les informations d’état.
- Un effet décoratif continu doit pouvoir être arrêté et doit être évalué au regard des critères applicables. Préfère une courte introduction puis un état statique.
- Pour les stries et caustiques, utilise une ressource légère ou une composition CSS limitée. Évite un flou animé plein écran. Prévois une surface opaque si les filtres sont indisponibles ou trop coûteux.
- Surveille le poids des médias, le JavaScript ajouté et les requêtes réseau. Charge la vidéo à la demande.

Vise les seuils Core Web Vitals : LCP ≤ 2,5 s, INP ≤ 200 ms et CLS ≤ 0,1 au 75e percentile, avec séparation mobile/bureau lorsque des données terrain suffisantes existent. En développement local, publie les mesures de laboratoire et leur protocole sans les présenter comme une validation terrain. Le score Lighthouse global ne remplace pas ces mesures ; le TBT n’est pas une mesure d’INP.

### 7.8. Qualité technique à contrôler pendant ce chantier

Examine les responsabilités des couches, la duplication, les contrats REST/GraphQL, les validations serveur, les migrations et la cohérence entre code et conteneurs. Toute correction doit être reliée à un défaut observé.

Vérifie les contrôles d’accès par rôle et par objet, la validation des JWT, la limitation des appels et les journaux sans secrets. Confirme le parcours d’authentification réellement utilisé et la gestion des jetons ; pour les clients publics, vérifie le flux OIDC avec PKCE et les redirections autorisées. Examine les règles CORS et la configuration HTTPS destinée au déploiement, en distinguant le développement local.

Préserve la séparation des données par domaine, l’idempotence et la Saga. N’ajoute pas de copie de stock dans MongoDB ni de lecture directe des tables d’un autre service pour faciliter un écran.

Les secteurs présents dans l’interface ne constituent pas une preuve de certification des pièces. Affiche uniquement les documents, validations et niveaux de traçabilité effectivement disponibles.

### 7.9. Organisation du chantier visuel

Place les jetons et composants réutilisables dans packages/ui selon sa structure réelle. Isole les effets visuels web et leurs solutions de repli. Respecte les points d’entrée existants des applications customer et admin.

Documente la direction artistique dans docs/design/reloop-art-direction.md et la provenance des photos dans docs/assets/ avec un manifest exploitable. Garde les médias dans l’organisation existante ou dans le stockage objet prévu ; documente leurs chemins. Évite les dépendances ajoutées pour un seul effet reproductible simplement.

Commence par une tranche complète : accueil, carte produit, fiche produit et tableau de gestion. Vérifie le rendu et les parcours, puis applique les composants stabilisés aux autres écrans concernés. Termine les tâches autorisées sans demander une validation pour chaque ajustement réversible.

Références à consulter pour les contrôles mesurés :

- https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html
- https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html
- https://www.w3.org/TR/WCAG22/
- https://web.dev/articles/vitals
