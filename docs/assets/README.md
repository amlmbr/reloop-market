# Photographies : provenance, licences, usage (2026-11-23)

Source unique : **Wikimedia Commons** (API MediaWiki, licence lue dans `extmetadata`). Aucune photographie n'a été générée par IA, aucun filigrane n'a été retiré, aucune image n'a été prise sur un site marchand. Le manifeste complet (URL de la page d'origine, auteur, licence, crédit exigé, date de récupération, dimensions, texte alternatif) est `photo-manifest.csv` ; il est produit par `scripts/photos_build.py` (recherche : `scripts/commons_probe.py`). Originaux : `photos/original/` ; variantes servies : `Frontend/apps/{customer,admin}/public/photos/` (AVIF/WebP/JPEG, 480/960/1600 px).

**Niveau de représentation : les 10 photos sont des illustrations de FAMILLE (ou éditoriales).** Aucune ne montre l'exemplaire vendu ni le modèle exact d'une référence du catalogue. L'interface le dit (pastille « Photo illustrative », légende, mention « photo du modèle exact indisponible »). Sans photo autorisée, elle affiche « Photo indisponible ».

| Id | Sujet | Auteur | Licence | Usage dans l'application |
|---|---|---|---|---|
| RL-PH-01 | tube de Pitot (capteur de pression) | Votpuske | CC BY 4.0 | capteurs de pression aéronautiques |
| RL-PH-02 | sonde lambda | Martin Olsson | CC BY-SA 3.0 | capteurs automobiles |
| RL-PH-03 | motoréducteurs | Ulfbastel | domaine public | moteurs automobiles, motoréducteurs industriels |
| RL-PH-04 | moteur électrique en coupe | Shixart1985 | CC BY 2.0 | moteurs aéronautiques/industriels ; entrée « Industrie » de l'accueil |
| RL-PH-05 | connecteur circulaire | ITT Cannon | domaine public | connecteurs ; photo d'ouverture de l'accueil |
| RL-PH-06 | unité de commande en coupe (Audi) | Matti Blume | CC BY-SA 4.0 | calculateurs automobiles ; entrée « Automobile » |
| RL-PH-07 | carte de calculateur embarqué | Krassotkin | CC0 | calculateurs aéronautiques ; entrée « Aéronautique civile » |
| RL-PH-08 | pompe centrifuge | Les Chatfield | CC BY 2.0 | pompes industrielles de circulation/rotatives |
| RL-PH-09 | joints | CEphoto, Uwe Aranas | CC BY-SA 3.0 | joints (aéronautique, industrie) |
| RL-PH-10 | maintenance aéronautique (éditoriale) | Airman 1st Class Kate Thornton | domaine public | embarquée, **non affichée** |

Règles de licence : l'attribution (auteur, licence, source) est affichée avec chaque photo (`photo-credit` sur la fiche ; légende sur l'accueil) avec un lien vers la page d'origine. Les licences CC BY-SA (RL-PH-02, 06, 09) imposent le partage à l'identique **de l'adaptation de la photo** (ici, les variantes redimensionnées/recompressées) ; elles ne contaminent ni le code ni le reste de l'interface. Pas de recadrage (ratio natif conservé). La conformité juridique n'a pas fait l'objet d'une revue par un juriste : le manifeste est la trace de ce qui a été lu sur Commons à la date indiquée.

## Ce qui manque
- Aucune photo d'**exemplaire** ni de **modèle exact** : à fournir par ReLoop (photos prises lors du contrôle) ou par un fournisseur avec permission écrite ; le modèle de données (`representation`, `credit`, `assetId`) est prêt à les accueillir.
- 24 des 47 références sectorielles n'ont aucune photo (affichent « Photo indisponible »).
- Crédit RL-PH-02 : point final résiduel (« Martin Olsson. ») venant de Commons.

## Avant / après (captures : `docs/evidence/design-20261123/`)
| Écran | Avant (`avant/`) | Après (`apres/`) |
|---|---|---|
| Accueil | illustration dessinée (engrenages), grille de cartes | bandeau thermique + photographie légendée, film en verre strié, secteurs avec photos et comptes réels |
| Carte produit | illustration générée « Visuel indicatif » | photo de famille 4:3 étiquetée, ou « Photo indisponible » |
| Fiche produit | visuels dessinés | galerie photo, zoom accessible, provenance et licence |
| Tableau Produits | vignette dessinée | vignette réelle ou « Photo indisponible » ; nature de la photo dans le détail |
