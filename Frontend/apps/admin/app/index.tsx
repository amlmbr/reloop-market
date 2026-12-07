/** Route « / » du back-office : vue d'ensemble (onglet 1). */
import React from 'react';
import { ScrollView } from 'react-native';
import { colors, spacing } from '@reloop/design-tokens';
import { Dashboard } from '../src/dashboard';

/** Vue d'ensemble : tableau de bord (indicateurs comparés, courbes, statuts, entonnoir, affluence, entrepôts, alertes). Le calcul est dans src/analytics.ts (testé). */
export default function Overview() {
  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1280, width: '100%', alignSelf: 'center' }}>
      <Dashboard />
    </ScrollView>
  );
}
