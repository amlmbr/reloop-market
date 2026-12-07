/**
 * Photographie de produit — version NATIVE (iOS / Android) : le chargement des photographies n'est PAS implémenté (les fichiers sont servis par l'application web) ;
 * l'écran affiche l'état explicite « Photo indisponible ». Statut : non testé sur appareil. La version web (photo.web.tsx) est la version vérifiée.
 */
import React from 'react';
import { View } from 'react-native';
import type { ProductImage } from '@reloop/shared-types';
import { borders, colors, radii, spacing } from '@reloop/design-tokens';
import { Text } from './index';
import type { PhotoVariant } from './photo-shared';

export function ProductPhoto({ name, variant = 'card', testID }: { image?: ProductImage | null; name: string; variant?: PhotoVariant; eager?: boolean; showBadge?: boolean; testID?: string }) {
  return (
    <View testID={testID ?? 'photo-frame'} accessible accessibilityRole="image" accessibilityLabel={`Photo indisponible : ${name}`}
      style={{ width: '100%', aspectRatio: 4 / 3, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surfaceAlt, borderRadius: radii.md, borderWidth: borders.thin, borderColor: colors.border, padding: spacing.sm }}>
      <Text variant="small" muted>Photo indisponible{variant === 'thumb' ? '' : ' sur mobile natif'}</Text>
    </View>
  );
}
