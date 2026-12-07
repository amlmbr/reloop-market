/**
 * Photographie de produit (WEB). Cadre à ratio RÉSERVÉ (aucun saut de mise en page), objet jamais déformé ni recadré (`object-fit: contain` sur fond ivoire),
 * variantes AVIF / WebP / JPEG à plusieurs largeurs (`<picture>`), chargement différé sauf l'image principale (`eager`), libellé de représentation visible,
 * et état « Photo indisponible » explicite quand aucune photographie autorisée n'existe ou que le fichier ne charge pas. Jamais une autre référence en substitut.
 */
import React, { useState } from 'react';
import type { ProductImage } from '@reloop/shared-types';
import { borders, colors, radii, spacing } from '@reloop/design-tokens';
import { PHOTO_SIZES, assetIdOf, photoWidths, representationLabel, type PhotoVariant } from './photo-shared';

const FORMATS: [string, string][] = [['avif', 'image/avif'], ['webp', 'image/webp']];

function Unavailable({ variant, name }: { variant: PhotoVariant; name: string }) {
  const small = variant === 'thumb';
  return (
    <div role="img" aria-label={`Photo indisponible : ${name}`} data-testid="photo-unavailable"
      style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: small ? 0 : 6, textAlign: 'center', padding: small ? 2 : spacing.md, color: colors.inkMuted }}>
      <svg width={small ? 18 : 34} height={small ? 18 : 34} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M4 8h3l1.5-2h7L17 8h3v11H4z" /><circle cx="12" cy="13.5" r="3.2" /><path d="M3 3l18 18" />
      </svg>
      {small ? null : <span style={{ fontFamily: SANS, fontWeight: 700, fontSize: 14, color: colors.ink }}>Photo indisponible</span>}
      {small || variant === 'card' ? null : <span style={{ fontFamily: SANS, fontSize: 13, maxWidth: 360 }}>Aucune photographie autorisée n'est enregistrée pour cette référence : l'absence n'est pas masquée par l'image d'une autre.</span>}
    </div>
  );
}

/** Même pile que les textes react-native-web : les <span> bruts n'héritent pas de la police des composants Text. */
const SANS = 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
export function ProductPhoto({ image, name, variant = 'card', eager = false, showBadge = true, testID }: { image?: ProductImage | null; name: string; variant?: PhotoVariant; eager?: boolean; showBadge?: boolean; testID?: string }) {
  const [failed, setFailed] = useState(false);
  const usable = image && !failed && !image.isPlaceholder ? image : null;
  const ratio = variant === 'gallery' && usable?.width && usable?.height ? usable.width / usable.height : variant === 'hero' && usable?.width && usable?.height ? usable.width / usable.height : 4 / 3;
  const id = usable ? assetIdOf(usable) : '';
  const widths = photoWidths(usable?.width);
  const src = (w: number, ext: string) => `/photos/${id}-${w}.${ext}`;
  const label = usable ? representationLabel(usable) : null;
  const radius = variant === 'thumb' ? radii.sm : variant === 'hero' ? radii.xl : radii.md;
  return (
    <div data-testid={testID ?? 'photo-frame'} data-photo-state={usable ? 'photo' : 'unavailable'} data-representation={usable?.representation ?? ''}
      style={{ position: 'relative', width: '100%', aspectRatio: String(ratio), maxHeight: variant === 'gallery' ? 520 : undefined, overflow: 'hidden', background: colors.surfaceAlt, borderRadius: radius, border: `${borders.thin}px solid ${colors.border}` }}>
      {usable ? (
        <picture>
          {FORMATS.map(([ext, type]) => <source key={ext} type={type} sizes={PHOTO_SIZES[variant]} srcSet={widths.map((w) => `${src(w, ext)} ${w}w`).join(', ')} />)}
          <img src={src(widths[Math.min(1, widths.length - 1)], 'jpg')} srcSet={widths.map((w) => `${src(w, 'jpg')} ${w}w`).join(', ')} sizes={PHOTO_SIZES[variant]}
            alt={usable.alt ?? name} width={usable.width ?? undefined} height={usable.height ?? undefined} loading={eager ? 'eager' : 'lazy'} decoding="async" {...(eager ? ({ fetchpriority: 'high' } as object) : {})}
            onError={() => setFailed(true)} style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain', display: 'block' }} />
        </picture>
      ) : <Unavailable variant={variant} name={name} />}
      {usable && showBadge && label && variant !== 'thumb' ? (
        <span data-testid="photo-badge" style={{ fontFamily: SANS, position: 'absolute', left: 8, bottom: 8, background: colors.surface, color: colors.ink, border: `${borders.thin}px solid ${colors.borderStrong}`, borderRadius: radii.pill, padding: '1px 8px', fontSize: 12, fontWeight: 700, lineHeight: '18px' }}>
          {label.short}
        </span>
      ) : null}
    </div>
  );
}
