/**
 * Photographies ÉDITORIALES de l'accueil (hors catalogue). Ce sont des photos illustratives d'une FAMILLE de pièces ou d'un geste de maintenance : elles ne montrent aucune
 * référence du catalogue. Fichiers : `public/photos/<id>-<largeur>.{avif,webp,jpg}` (scripts/photos_build.py) ; sources, auteurs et licences : docs/assets/photo-manifest.csv.
 */
import type { ProductImage } from '@reloop/shared-types';

const family = (id: string, width: number, height: number, alt: string, credit: string, source: string, license: string): ProductImage => ({
  path: `/photos/${id}`, assetId: id, alt, credit, source, license, width, height, representation: 'family', isPlaceholder: false,
});

export const HERO_PHOTO = family('RL-PH-05', 1800, 1229,
  'Connecteur circulaire multibroches ITT Cannon, contacts dorés : photo illustrative de la famille des connecteurs',
  'ITT Cannon — Public domain — via Wikimedia Commons', 'https://commons.wikimedia.org/wiki/File:CIR_Connector.jpg', 'Public domain');

export const SECTOR_PHOTOS: Record<'AUTOMOTIVE' | 'AERONAUTICS' | 'INDUSTRIAL', { image: ProductImage; caption: string }> = {
  AUTOMOTIVE: {
    image: family('RL-PH-06', 2142, 1714, "Unité de commande d'un moteur électrique Audi e-tron, en coupe : photo illustrative de la famille des calculateurs automobiles",
      'Matti Blume — CC BY-SA 4.0 — via Wikimedia Commons', 'https://commons.wikimedia.org/wiki/File:Audi_electric_motor_control,_Paris_Motor_Show_2018,_Paris_(1Y7A1113).jpg', 'CC BY-SA 4.0'),
    caption: 'Unité de commande en coupe — famille des calculateurs',
  },
  AERONAUTICS: {
    image: family('RL-PH-07', 3384, 1900, "Carte de calculateur embarqué d'une sonde spatiale, musée de l'Institut d'aviation de Moscou : photo illustrative de la famille des calculateurs embarqués",
      'Krassotkin — CC0 — via Wikimedia Commons', 'https://commons.wikimedia.org/wiki/File:Wikitrip_to_MAI_museum_2016-02-02_079.JPG', 'CC0'),
    caption: 'Carte de calculateur embarqué — famille des calculateurs',
  },
  INDUSTRIAL: {
    image: family('RL-PH-04', 3840, 2555, 'Moteur électrique en coupe : rotor, stator et bobinages visibles : photo illustrative de la famille des moteurs électriques',
      'Shixart1985 — CC BY 2.0 — via Wikimedia Commons', 'https://commons.wikimedia.org/wiki/File:Detailed_view_of_a_cutaway_electric_motor_showing_internal_parts_and_design.jpg', 'CC BY 2.0'),
    caption: 'Moteur électrique en coupe — famille des moteurs',
  },
};
