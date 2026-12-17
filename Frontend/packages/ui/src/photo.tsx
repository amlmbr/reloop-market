/**
 * Photographie de produit — React Native PUR (iOS, Android et web via react-native-web, un seul code) : cadre à ratio réservé, image jamais déformée
 * (`contain`), libellé de représentation visible, état « Photo indisponible » explicite quand aucune photographie autorisée n'existe ou que le fichier ne charge pas.
 * Les fichiers sont ceux de l'application web (`/photos/<asset>-<largeur>.jpg`) : sur mobile ils sont lus à l'adresse EXPO_PUBLIC_MEDIA_URL
 * (par défaut la boutique web locale, http://localhost:8081 ; en production, le CDN ou le serveur statique des médias). Le JPEG est le seul format lu partout.
 */
import React, { useState } from 'react';
import { Image, PixelRatio, Platform, View, useWindowDimensions } from 'react-native';
import type { ProductImage } from '@reloop/shared-types';
import { borders, colors, radii, spacing } from '@reloop/design-tokens';
import { Text } from './index';
import { assetIdOf, isUploaded, photoWidths, representationLabel, type PhotoVariant } from './photo-shared';
import { t } from './i18n';

declare const process: { env: Record<string, string | undefined> };   // Expo remplace `process.env.EXPO_PUBLIC_*` à la construction

/** Adresse de base des médias (photographies, film) : variable PUBLIQUE, aucun secret. */
export const MEDIA_URL = Platform.OS === 'web' ? '' : (process.env.EXPO_PUBLIC_MEDIA_URL ?? 'http://localhost:8081').replace(/\/$/, '');   // web : même origine que la boutique

/** Adresse de la passerelle d'API (même variable PUBLIQUE que les applications) : les photographies envoyées en sont lues, sans jeton. */
const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:18081').replace(/\/$/, '');

export function ProductPhoto({ image, name, variant = 'card', showBadge = true, testID }: { image?: ProductImage | null; name: string; variant?: PhotoVariant; eager?: boolean; showBadge?: boolean; testID?: string }) {
  const [failed, setFailed] = useState(false);
  const { width: screen } = useWindowDimensions();
  const usable = image && !failed && !image.isPlaceholder ? image : null;
  const ratio = (variant === 'gallery' || variant === 'hero') && usable?.width && usable?.height ? usable.width / usable.height : 4 / 3;
  const radius = variant === 'thumb' ? radii.sm : variant === 'hero' ? radii.xl : radii.md;
  const frame = { width: '100%' as const, aspectRatio: ratio, overflow: 'hidden' as const, backgroundColor: colors.surfaceAlt, borderRadius: radius, borderWidth: borders.thin, borderColor: colors.border };
  if (!usable) {
    return (
      <View testID={testID ?? 'photo-frame'} accessible accessibilityRole="image" accessibilityLabel={t(`Photo indisponible : ${name}`)}
        style={{ ...frame, alignItems: 'center', justifyContent: 'center', padding: variant === 'thumb' ? 2 : spacing.md }}>
        {variant === 'thumb' ? null : <Text variant="small" muted>Photo indisponible</Text>}
      </View>
    );
  }
  const widths = photoWidths(usable.width);
  // Plus petite variante qui couvre la largeur affichée (vignette : la plus petite ; carte : ~la moitié de l'écran ; galerie / ouverture : presque tout l'écran) à la densité de l'écran.
  const need = (variant === 'thumb' ? 96 : variant === 'card' ? screen / 2 : Math.min(screen, 900)) * PixelRatio.get();
  const width = widths.find((w) => w >= need) ?? widths[widths.length - 1];
  const label = representationLabel(usable);
  return (
    <View testID={testID ?? 'photo-frame'} style={frame}>
      <Image source={{ uri: isUploaded(usable) ? `${API_URL}${usable.path}` : `${MEDIA_URL}/photos/${assetIdOf(usable)}-${width}.jpg` }} accessible accessibilityRole="image" accessibilityLabel={usable.alt ?? name}
        resizeMode="contain" onError={() => setFailed(true)} style={{ width: '100%', height: '100%' }} />
      {showBadge && label && variant !== 'thumb' ? (
        <View testID="photo-badge" style={{ position: 'absolute', left: 8, bottom: 8, backgroundColor: colors.surface, borderColor: colors.borderStrong, borderWidth: borders.thin, borderRadius: radii.pill, paddingHorizontal: 10, paddingVertical: 3 }}>
          <Text variant="small">{label.short}</Text>
        </View>
      ) : null}
    </View>
  );
}
