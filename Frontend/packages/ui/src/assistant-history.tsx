/**
 * Historique des conversations de l'assistant (boutique et back-office) : liste des conversations conservées par le serveur (30 jours), reprise d'une conversation, nouvelle conversation et
 * « Nouvelle fenêtre » (web : ouvre l'assistant dans une autre fenêtre du navigateur, pour poser deux questions en parallèle). La liste ne contient que les conversations de l'utilisateur connecté.
 */
import React, { useState } from 'react';
import { Platform, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { colors, spacing, status as statusColors } from '@reloop/design-tokens';
import { Button, Card, Text, formatDateTime, t } from './index';

export interface ConversationSummary { id: string; title: string; created_at: string; updated_at: string }

export function AssistantHistory({ load, onPick, onNew, currentId, busy, queryKey, newWindowUrl, testID = 'assistant-history' }: {
  load: () => Promise<{ items: ConversationSummary[] }>;
  onPick: (id: string) => void | Promise<void>;
  onNew: () => void;
  currentId?: string;
  busy?: boolean;
  queryKey: string;
  newWindowUrl?: string;
  testID?: string;
}) {
  const [open, setOpen] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const q = useQuery({ queryKey: ['assistant-history', queryKey], enabled: open, queryFn: load, staleTime: 0 });
  const web = Platform.OS === 'web' && typeof window !== 'undefined';
  return (
    <View testID={testID} style={{ gap: spacing.sm }}>
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        <Button testID="assistant-new" label="Nouvelle conversation" variant="secondary" disabled={busy} onPress={() => { setOpen(false); onNew(); }} />
        <Button testID="assistant-history-toggle" label={open ? 'Masquer l\'historique' : 'Historique'} variant="ghost" selected={open} onPress={() => setOpen((o) => !o)} />
        {web && newWindowUrl ? <Button testID="assistant-new-window" label="Nouvelle fenêtre" variant="ghost" accessibilityLabel={t('Ouvrir l’assistant dans une nouvelle fenêtre')}
          onPress={() => { window.open(newWindowUrl, '_blank', 'noopener,width=520,height=820'); }} /> : null}
      </View>
      {open ? (
        <Card testID="assistant-history-list" style={{ gap: spacing.xs }}>
          {q.isLoading ? <Text variant="small" muted>Chargement de l'historique…</Text> : q.isError ? <Text variant="small" style={{ color: statusColors.danger.fg }} testID="assistant-history-error">Historique indisponible pour le moment.</Text>
            : (q.data?.items.length ?? 0) === 0 ? <Text variant="small" muted testID="assistant-history-empty">Aucune conversation enregistrée pour le moment.</Text>
            : q.data!.items.slice(0, 20).map((c) => (
              <Button key={c.id} testID={`assistant-history-${c.id}`} variant={c.id === currentId ? 'primary' : 'ghost'} disabled={busy} accessibilityLabel={t(`Reprendre la conversation ${c.title}`)}
                label={`${c.title.length > 60 ? `${c.title.slice(0, 57)}…` : c.title} · ${formatDateTime(c.updated_at)}`}
                onPress={() => { setProblem(null); void Promise.resolve(onPick(c.id)).then(() => setOpen(false)).catch(() => setProblem('Cette conversation ne peut pas être rouverte.')); }} />
            ))}
          {problem ? <Text variant="small" style={{ color: statusColors.danger.fg }} testID="assistant-history-problem">{problem}</Text> : null}
          <Text variant="caption" muted>Les conversations sont conservées 30 jours et vous seul les voyez.</Text>
        </Card>
      ) : null}
    </View>
  );
}
