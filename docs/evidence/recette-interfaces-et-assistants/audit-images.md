# Audit des images des produits

Date : 2026-12-16. Catalogue en service sur le poste de développement, lu avec un compte administrateur de démonstration ; **aucune donnée modifiée**. Liste complète : [images/inventaire.csv](images/inventaire.csv).

## Comptage

« Actif » = statut `ACTIVE`. Une référence `INACTIVE` publiée existe et n'est pas comptée.

| Produits actifs | Total | Photo accessible | Sans photo | Image référencée mais inaccessible |
|---|---|---|---|---|
| **Tous** | 49 | 23 | 26 | 0 |
| publiés (visibles en boutique) | 47 | 23 | 24 | 0 |
| brouillons | 2 | 0 | 2 | 0 |

Chaque ligne se recompose : total = accessible + sans photo + inaccessible. Accessible = chaque fichier demandé par l'application (toutes ses largeurs) répond 200 avec un contenu image ; 27 fichiers distincts vérifiés, aucun en échec. Aucun produit de test restant.

## Nature des photos

- **Photo réelle de l'exemplaire vendu : aucune.** **Photo du modèle exact : aucune.**
- **23 photos, toutes des illustrations de famille** (photographies réelles d'autres objets, Wikimedia Commons). Provenance établie pour les 23 (auteur, licence, page d'origine), identique au manifeste `docs/assets/photo-manifest.csv` ; les pages d'origine n'ont pas été rouvertes ce jour.
- Images téléversées depuis le back-office présentes au catalogue : **aucune** (les essais sont retirés par les tests).

## Pertinence du sujet (lecture visuelle par le développeur, pas par un expert)

Cohérentes : **9** produits ; approximatives : **10** ; **inadaptées : 4**.

| Photo | Jugement | Produits | Auteur | Licence | Source |
|---|---|---|---|---|---|
| RL-PH-01 | approximative : tube de Pitot (mesure de vitesse) pour un capteur de pression cabine | 1 : RL-AERSNS-0001 | Votpuske | CC BY 4.0 | [page d'origine](https://commons.wikimedia.org/wiki/File:Pitot_tube_(Kollsman_AN5816-2).jpg) |
| RL-PH-02 | inadaptée : sonde lambda (gaz d'échappement) pour un capteur de vitesse de roue et un capteur de pression des pneus | 2 : RL-AUTSNS-0001, RL-AUTSNS-0002 | Martin Olsson. | CC BY-SA 3.0 | [page d'origine](https://commons.wikimedia.org/wiki/File:Lambda_sond_till_volvo240_etc.jpg) |
| RL-PH-03 | cohérente : motoréducteurs | 3 : RL-AUTMOT-0001, RL-AUTMOT-0002, RL-MOT-0004 | Ulfbastel | Public domain | [page d'origine](https://commons.wikimedia.org/wiki/File:Gearmotors.jpg) |
| RL-PH-04 | approximative : grand moteur industriel en coupe pour des servomoteurs et de petits moteurs | 5 : RL-AERMOT-0001, RL-AERMOT-0002, RL-MOT-0001, RL-MOT-0002, RL-MOT-0003 | Shixart1985 | CC BY 2.0 | [page d'origine](https://commons.wikimedia.org/wiki/File:Detailed_view_of_a_cutaway_electric_motor_showing_internal_parts_and_design.jpg) |
| RL-PH-05 | cohérente : connecteurs circulaires | 2 : RL-AERACC-0001, RL-AUTACC-0001 | ITT Cannon | Public domain | [page d'origine](https://commons.wikimedia.org/wiki/File:CIR_Connector.jpg) |
| RL-PH-06 | cohérente : unité de commande électronique en coupe | 2 : RL-AUTBRD-0001, RL-AUTBRD-0002 | Matti Blume | CC BY-SA 4.0 | [page d'origine](https://commons.wikimedia.org/wiki/File:Audi_electric_motor_control,_Paris_Motor_Show_2018,_Paris_(1Y7A1113).jpg) |
| RL-PH-07 | cohérente : carte de calculateur embarqué | 2 : RL-AERBRD-0001, RL-AERBRD-0002 | Krassotkin | CC0 | [page d'origine](https://commons.wikimedia.org/wiki/File:Wikitrip_to_MAI_museum_2016-02-02_079.JPG) |
| RL-PH-08 | approximative : ancienne pompe industrielle de grande taille pour de petites pompes | 4 : RL-PMP-0002, RL-PMP-0003, RL-PMP-0006, RL-PMP-0007 | Les Chatfield | CC BY 2.0 | [page d'origine](https://commons.wikimedia.org/wiki/File:Gwynnes_centrifugal_pump_Brede_Waterworks.jpg) |
| RL-PH-09 | inadaptée : rotules mécaniques pour des joints d'étanchéité | 2 : RL-ACC-0001, RL-AERACC-0002 | CEphoto, Uwe Aranas | CC BY-SA 3.0 | [page d'origine](https://commons.wikimedia.org/wiki/File:Lens-ring-gaskets-01.jpg) |

**Anomalie ouverte, non corrigée :** les 4 illustrations inadaptées peuvent tromper malgré la mention « illustrative ». Correction proposée : retirer ces images (la fiche affichera « Photo indisponible ») ou les remplacer par des photographies sous licence montrant le bon type de pièce. Elle modifie les données de démonstration et n'a pas été faite.

## Affichage vérifié (boutique, navigateur Chromium 1280 × 900)

| Contrôle | Résultat |
|---|---|
| Toutes les pages du catalogue | 47 cartes : 23 photos chargées, 24 « Photo indisponible », 0 écart avec les données |
| Toutes les fiches publiées | 47/47 conformes |
| Mentions des 23 fiches avec photo | 23/23 : pastille « Photo illustrative », crédit et licence, lien d'origine, « Photo du modèle exact indisponible » |
| Illustration présentée comme photo de l'exemplaire | 0 |
| Fichier référencé injoignable (requête coupée, `RL-ACC-0001`) | « Photo indisponible » ; la ligne de crédit reste affichée dessous |
| Image téléversée : envoi, aperçu, tableau, détail, boutique, retrait | `admin-product-photo` 6/6 dans la suite complète sur `092a878` (`suites/final-navigateur.log`) |

Preuves : [images/affichage.json](images/affichage.json), [catalogue](images/catalogue-page-1.png), [fiche avec photo](images/fiche-avec-photo.png), [fiche sans photo](images/fiche-sans-photo.png), [image injoignable](images/fiche-image-injoignable.png).

## Limites

- Affichage vérifié sur navigateur de bureau seulement pour cet audit ; téléphone émulé couvert par la suite navigateur ; **applications natives Android et iOS non exécutées**.
- Une référence peut porter plusieurs images ; ici chaque produit avec photo en a une.
- Les licences CC BY-SA imposent le partage à l'identique de l'image : à respecter en cas de réutilisation hors de l'application.
