/** Filtres repliables sur téléphone (toujours affichés ailleurs). */
import React, { useState } from 'react';
import { View } from 'react-native';
import { spacing } from '@reloop/design-tokens';
import { Button } from './index';
import { useBreakpoint } from './shell';

/**
 * Filtres d'une liste : toujours affichés sur tablette et bureau ; sur téléphone ils sont repliés derrière un bouton « Filtres (n) » (n = filtres actifs)
 * pour que la liste reste visible sans défiler. Ouverture et fermeture sont nettes (aucune animation à réduire) ; l'état des filtres vit dans la page, pas ici :
 * replier ou redimensionner ne les perd pas.
 */
export function CollapsibleFilters({ activeCount = 0, children, testID = 'filters' }: { activeCount?: number; children: React.ReactNode; testID?: string }) {
  const bp = useBreakpoint();
  const [open, setOpen] = useState(false);
  if (bp !== 'phone') return <View testID={testID} style={{ gap: spacing.sm }}>{children}</View>;
  return (
    <View testID={testID} style={{ gap: spacing.sm }}>
      <Button testID={`${testID}-toggle`} label={open ? 'Masquer les filtres' : activeCount > 0 ? `Filtres (${activeCount})` : 'Filtres'} accessibilityLabel={open ? 'Masquer les filtres' : 'Afficher les filtres'} variant="secondary" onPress={() => setOpen((v) => !v)} />
      {open ? <View style={{ gap: spacing.sm }}>{children}</View> : null}
    </View>
  );
}
