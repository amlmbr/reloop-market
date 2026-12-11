/** Règles communes aux photographies de produits (web et natif) : libellés de représentation, variantes disponibles, identifiant d'asset. */
import type { ProductImage } from '@reloop/shared-types';

export type PhotoVariant = 'card' | 'thumb' | 'gallery' | 'hero';

/**
 * Ce que la photo REPRÉSENTE. Trois niveaux (docs/assets/README.md) :
 *  - instance : photo de l'exemplaire réel (liée à son identifiant et à sa provenance) ;
 *  - model    : photo du modèle ou de la référence exacte ;
 *  - family   : photo ILLUSTRATIVE d'une famille de pièces : elle ne montre pas la pièce vendue et ne prouve ni compatibilité ni état.
 */
export function representationLabel(image?: Pick<ProductImage, 'representation' | 'isPlaceholder'> | null): { short: string; long: string } | null {
  if (!image) return null;
  if (image.isPlaceholder) return { short: 'Illustration', long: 'Illustration générée : elle ne représente pas la pièce vendue.' };
  switch (image.representation) {
    case 'instance': return { short: "Photo de l'exemplaire", long: "Photo de l'exemplaire réel, liée à son identifiant et à sa provenance." };
    case 'model': return { short: 'Photo du modèle', long: "Photo du modèle — état de l'exemplaire à consulter." };
    case 'family': return { short: 'Photo illustrative', long: "Photo illustrative d'une famille de pièces : elle ne montre pas la pièce vendue et ne prouve ni compatibilité ni état." };
    default: return { short: 'Photo', long: "Photographie sans précision de représentation." };
  }
}

/** Identifiant d'asset déduit du chemin enregistré dans le catalogue (`/photos/RL-PH-06` → `RL-PH-06`). */
export const assetIdOf = (image: Pick<ProductImage, 'path' | 'assetId'>): string => image.assetId ?? image.path.split('/').pop()!.replace(/\.[a-z0-9]+$/i, '');

/** Préfixe des photographies ENVOYÉES depuis le back-office (ADR-038) : servies par le catalogue (via la passerelle), en une seule taille, pas par les fichiers statiques `/photos/`. */
export const UPLOADED_PREFIX = '/v1/catalog/images/';
export const isUploaded = (image: Pick<ProductImage, 'path'>): boolean => image.path.startsWith(UPLOADED_PREFIX);

/** Largeurs réellement produites par scripts/photos_build.py : 480, 960, 1600 px, plafonnées à la largeur de l'original. */
export function photoWidths(width?: number | null): number[] {
  const max = width && width > 0 ? width : 1600;
  return [...new Set([480, 960, 1600].map((w) => Math.min(w, max)))].sort((a, b) => a - b);
}

export const PHOTO_SIZES: Record<PhotoVariant, string> = {
  card: '(min-width: 1100px) 280px, (min-width: 700px) 33vw, 92vw',
  thumb: '64px',
  gallery: '(min-width: 1100px) 560px, 100vw',
  hero: '(min-width: 900px) 520px, 100vw',
};
