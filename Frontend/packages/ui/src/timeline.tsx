/** Chronologie textuelle d'une commande : un état réel par ligne, sens porté par le libellé et un symbole. */
import React from 'react';
import { View } from 'react-native';
import { borders, colors, orderStatus, spacing, status as statusColors, type StatusTone } from '@reloop/design-tokens';
import { Text, formatDateTime } from './index';

export interface TimelineEntry { status: string | null | undefined; at?: string | null }

const ICON: Record<StatusTone, string> = { success: '✓', danger: '✕', warning: '!', info: '•', neutral: '•' };

/**
 * Chronologie TEXTUELLE d'une commande : un état réel par ligne (libellé français, date Europe/Paris), le dernier mis en évidence.
 * Le sens n'est pas porté par la couleur seule : chaque point contient un symbole (✓ réussi, ✕ échec, ! à surveiller) en plus du libellé.
 */
export function OrderStatusTimeline({ entries, testID }: { entries: TimelineEntry[]; testID?: string }) {
  return (
    <View testID={testID} accessibilityRole="list" style={{ gap: 0 }}>
      {entries.map((e, i) => {
        const s = orderStatus[e.status ?? ''] ?? { label: e.status ?? 'État inconnu', tone: 'neutral' as StatusTone };
        const c = statusColors[s.tone];
        const last = i === entries.length - 1;
        return (
          <View key={i} accessibilityRole="listitem" accessibilityLabel={`${s.label}${e.at ? `, ${formatDateTime(e.at)}` : ''}${last ? ', état actuel' : ''}`} style={{ flexDirection: 'row', gap: spacing.md }}>
            <View style={{ alignItems: 'center', width: 24 }}>
              <View style={{ width: 24, height: 24, borderRadius: 12, backgroundColor: c.bg, borderWidth: last ? borders.strong : borders.thin, borderColor: last ? colors.borderStrong : c.fg, alignItems: 'center', justifyContent: 'center' }}>
                <Text variant="caption" style={{ color: c.fg, fontWeight: '800', lineHeight: 14 }}>{ICON[s.tone]}</Text>
              </View>
              {last ? null : <View style={{ width: 2, flex: 1, minHeight: 16, backgroundColor: colors.border }} />}
            </View>
            <View style={{ flex: 1, paddingBottom: last ? 0 : spacing.md, gap: 2 }}>
              <Text style={{ fontWeight: last ? '700' : '500' }}>{s.label}</Text>
              {e.at ? <Text variant="small" muted>{formatDateTime(e.at)}</Text> : null}
            </View>
          </View>
        );
      })}
    </View>
  );
}
