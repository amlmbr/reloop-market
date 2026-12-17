# Audit des images des produits

Date : 2026-12-17, après la nouvelle association des photos. Catalogue en service sur le poste de développement, lu avec un compte administrateur de démonstration. Liste complète : [images/inventaire.csv](images/inventaire.csv).

## Comptage
« Actif » = statut `ACTIVE`. La référence inactive (RL-ACC-0003) n'est pas comptée.

| Produits actifs | Total | Photo accessible | Sans photo | Image référencée mais inaccessible |
|---|---|---|---|---|
| **Tous** | 49 | 42 | 7 | 0 |
| publiés (visibles en boutique) | 47 | 41 | 6 | 0 |
| brouillons | 2 | 1 | 1 | 0 |

**Pourquoi 49 actifs et 47 publiés :** les deux autres sont des **brouillons**, RL-ACC-0004 (Support de portafiltre) et RL-ACC-0005 (Raccord inox), invisibles en boutique.

Accessible = chaque fichier demandé par l'application (toutes ses largeurs) répond 200 avec un contenu image. Aucun produit de test restant, aucune mention (crédit, licence, source, texte alternatif) manquante.

## Évolution
| | 2026-12-16 | 2026-12-17 |
|---|---|---|
| Actifs avec photo / sans photo | 23 / 26 | 42 / 7 |
| Photos cohérentes / approximatives / inadaptées (lecture du développeur) | 9 / 10 / 4 | 33 / 9 / 0 |

- **Retirées** : sonde lambda (capteurs de roue et de pneus), joints à lentille (joints d'étanchéité), tube de Pitot (pression cabine), grand moteur en coupe (petits moteurs), grande pompe ancienne (petites pompes). Les images restent dans la bibliothèque.
- **Correction de l'audit précédent** : RL-PH-09 ne montre pas des rotules mais des **joints à lentille métalliques** pour hautes pressions. Le retrait reste justifié (mauvais type de joint).
- Le réensemencement ne réintroduit pas les anciennes associations (règles dans `Backend/data/database/seeds/photos.py`) et ne touche pas un produit dont les images ont été choisies au back-office.

## Nature des photos
**Aucune photo d'exemplaire ni de modèle exact** : les références de démonstration sont synthétiques. Toutes les photos sont des illustrations de famille, affichées comme telles. Pertinence jugée à l'œil par le développeur, pas par un expert métier.

| Photo | Sujet | Jugement | Références (préfixe RL- omis) | Auteur | Licence | Source |
|---|---|---|---|---|---|---|
| PH-03 | motoréducteurs | cohérente | AUTMOT-0001, AUTMOT-0002, MOT-0004 | Ulfbastel | Public domain | [origine](https://commons.wikimedia.org/wiki/File:Gearmotors.jpg) |
| PH-05 | connecteurs multibroches | cohérente | AERACC-0001, AUTACC-0001 | ITT Cannon | Public domain | [origine](https://commons.wikimedia.org/wiki/File:CIR_Connector.jpg) |
| PH-06 | calculateurs automobiles | approximative : unité de commande d'un moteur électrique pour un calculateur moteur ou de boîte | AUTBRD-0001, AUTBRD-0002 | Matti Blume | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Audi_electric_motor_control,_Paris_Motor_Show_2018,_Paris_%281Y7A1113%29.jpg) |
| PH-07 | calculateurs embarqués | approximative : carte d'une sonde spatiale pour un calculateur d'avion | AERBRD-0001, AERBRD-0002 | Krassotkin | CC0 | [origine](https://commons.wikimedia.org/wiki/File:Wikitrip_to_MAI_museum_2016-02-02_079.JPG) |
| PH-11 | capteurs de vitesse de roue (ABS) | cohérente | AUTSNS-0001 | Hans Haase | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:ABS_Sensor_VAG_IMG_0562.JPG) |
| PH-12 | capteurs de pression des pneus | cohérente | AUTSNS-0002 | Sinafe | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:DTPMS_direct_Tire-pressure_monitoring_system_sensors.jpg) |
| PH-13 | pompes vibratoires | cohérente | PMP-0001, PMP-0005 | Raimond Spekking | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Philips_HD8823_-_water_pump_Ulka_EP5GW-5029.jpg) |
| PH-14 | pompes à huile | cohérente | AUTPMP-0002 | Ll1324 | CC0 | [origine](https://commons.wikimedia.org/wiki/File:Oil_Pump_from_Toyota_Coaster_Bus.JPG) |
| PH-15 | joints toriques d'étanchéité | cohérente | AERACC-0002 | de:User:Ilja | CC BY-SA 3.0 | [origine](https://commons.wikimedia.org/wiki/File:Oring_gr.jpg) |
| PH-16 | détecteurs de présence inductifs | cohérente | SNS-0006 | Lucasbosch | CC BY-SA 3.0 | [origine](https://commons.wikimedia.org/wiki/File:Pepperl%2BFuchs_inductive_proximity_switch_3RG4113-3AG33-PF.jpg) |
| PH-17 | capteurs de niveau à flotteur | cohérente | SNS-0003 | Honmingjun | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Float_switches.jpg) |
| PH-18 | débitmètres | cohérente | SNS-0004 | Raimond Spekking | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Philips_HD8823_-_flow_meter_932-9521-B-5038.jpg) |
| PH-19 | sondes de température | cohérente | SNS-0001 | User:Harke | CC BY-SA 3.0 | [origine](https://commons.wikimedia.org/wiki/File:ThermocoupleProbe.jpg) |
| PH-20 | capteurs de pression à souder | approximative : capteur à souder sur carte pour des capteurs de pression | AERSNS-0001, SNS-0002 | Medvedev | CC BY-SA 3.0 | [origine](https://commons.wikimedia.org/wiki/File:Digital_Pressure_Sensor.jpg) |
| PH-21 | sondes de température d'essai moteur | approximative : sonde d'essai de réacteur pour un capteur de température de série | AERSNS-0002 | Unknown authorUnknown author or not provided | Public domain | [origine](https://commons.wikimedia.org/wiki/File:GAS_COOLED_THERMOCOUPLE_PROBE_-_NARA_-_17418595.jpg) |
| PH-22 | cartes de commande | cohérente | BRD-0001, BRD-0005 | Raimond Spekking | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Philips_HD8823_-_board_1-4696.jpg) |
| PH-23 | cartes de puissance | cohérente | BRD-0004 | Raimond Spekking | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Springlane_Mila_Mini_-_board_1-3742.jpg) |
| PH-24 | cartes d'alimentation | cohérente | BRD-0002, BRD-0006 | Retired electrician | CC0 | [origine](https://commons.wikimedia.org/wiki/File:24V3A_and_24V9A_AC-DC_SMPS_boards_02%28DXO%29.jpg) |
| PH-25 | cartes d'affichage | cohérente | BRD-0003, BRD-0007 | Raimond Spekking | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Philips_HD8823_-_board_2-3924.jpg) |
| PH-26 | pompes rotatives à palettes | cohérente | PMP-0002, PMP-0006 | Original uploader was Xlory at fr.wikipedia | CC BY-SA 3.0 | [origine](https://commons.wikimedia.org/wiki/File:Pompe_palettes.jpg) |
| PH-27 | pompes doseuses péristaltiques | cohérente | PMP-0004, PMP-0008 | Cjp24 | CC BY-SA 3.0 | [origine](https://commons.wikimedia.org/wiki/File:Peristaltic_pump.jpg) |
| PH-28 | pompes de circulation | cohérente | PMP-0003, PMP-0007 | The RedBurn | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Wilo_Yonos_PICO_circulator_pump.jpg) |
| PH-29 | moteurs de broyeur | cohérente | MOT-0001 | Raimond Spekking | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Philips_HD8823_-_grinder_with_motor_Philips_Cod42194405481-3933.jpg) |
| PH-30 | petits moteurs électriques | cohérente | MOT-0002, MOT-0003 | Raimond Spekking | CC BY-SA 4.0 | [origine](https://commons.wikimedia.org/wiki/File:Bauer_Bosch_VCC_836_-_drive_unit_-_Matsushita_VRD0026-41321.jpg) |
| PH-31 | pompes hydrauliques d'avion | approximative : pompes en place dans un avion ancien | AERPMP-0001 | Valder137 | CC BY 2.0 | [origine](https://commons.wikimedia.org/wiki/File:Hughes_H-4_Hercules_Interior_Hydraulic_pumps_EASM_4Feb2010_%2814591080835%29.jpg) |
| PH-32 | pompes à carburant d'avion | cohérente | AERPMP-0002 | Leksey | CC0 | [origine](https://commons.wikimedia.org/wiki/File:Nv82fuelhighpreassure.jpg) |
| PH-33 | raccords de tube inox | cohérente | ACC-0005 | HPS Solutions GmbH | CC BY-SA 3.0 de | [origine](https://commons.wikimedia.org/wiki/File:Fitok_Tube_Fittings.jpg) |
| PH-34 | flexibles hydrauliques | approximative : flexibles d'une machine, pas d'une automobile | AUTACC-0002 | Nenad Stojkovic | CC BY 2.0 | [origine](https://www.flickr.com/photos/202846129@N03/54553064876) |

## Références sans photo
| Référence | Libellé | Publication | Blocage |
|---|---|---|---|
| RL-ACC-0001 | Joint de groupe | published | aucune photo réutilisable d'un joint de groupe de machine à café |
| RL-ACC-0002 | Filtre de rechange | published | le libellé ne dit pas quoi filtrer |
| RL-ACC-0004 | Support de portafiltre | draft | aucune image du bon objet retenue |
| RL-AERMOT-0001 | Servomoteur de gouverne | published | aucune photo réutilisable d'un actionneur d'avion |
| RL-AERMOT-0002 | Moteur d'actionneur de volet | published | aucune photo réutilisable d'un actionneur d'avion |
| RL-AUTPMP-0001 | Pompe de direction assistée | published | images trouvées annotées ou décorées, non exploitables |
| RL-SNS-0005 | Sonde NTC | published | seules des thermistances de limitation de courant trouvées |

Recherches faites sur Wikimedia Commons (recherche et catégories, à faible débit) puis sur Openverse, qui a arrêté les requêtes anonymes pour 24 h : la recherche peut être reprise plus tard.

## Affichage vérifié (boutique, navigateur Chromium 1280 × 900)
| Contrôle | Résultat |
|---|---|
| Toutes les pages du catalogue | 47 cartes : 41 photos chargées, 6 « Photo indisponible », 0 écart avec les données |
| Toutes les fiches publiées | 47/47 conformes |
| Mentions des fiches avec photo | 41/41 : « Photo illustrative », crédit et licence, lien d'origine, « Photo du modèle exact indisponible » |
| Illustration présentée comme photo de l'exemplaire | 0 |
| Fichier injoignable (requête coupée, `RL-AERACC-0001`) | « Photo indisponible » ; la ligne de crédit reste affichée dessous |

Preuves : [images/affichage.json](images/affichage.json), [catalogue](images/catalogue-page-1.png), [fiche avec photo](images/fiche-avec-photo.png), [fiche sans photo](images/fiche-sans-photo.png), [image injoignable](images/fiche-image-injoignable.png).

## Limites
- Affichage vérifié sur navigateur de bureau seulement pour cet audit ; **applications natives Android et iOS non exécutées**.
- Les licences CC BY-SA imposent le partage à l'identique de l'image redimensionnée.
- Les attributs synthétiques de certaines références ne correspondent pas à leur libellé (par exemple une plage en mL/s pour un capteur de vitesse de roue) : les photos suivent le **libellé**.
