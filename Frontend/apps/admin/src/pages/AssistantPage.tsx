/**
 * Route « /assistant » : assistant interne (innovation A6). Azure/Foundry en principe, Llama local en secours — l'état RÉEL des deux est affiché (jamais « prêt » sans preuve).
 * L'assistant agit avec les droits de l'utilisateur ; ses réponses citent leurs sources ; les pages qu'il propose d'ouvrir passent par une table fermée de routes et un accusé.
 */
import React, { useState } from 'react';
import { ScrollView, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { AssistantHistory, Badge, Button, Card, ErrorState, LoadingList, Notice, Text, TextField, useLang } from '@reloop/ui';
import { colors, spacing, displayLocale } from '@reloop/design-tokens';
import { NoRight, PageHeader } from '../components/Shell';
import { useApi } from '../api/ApiProvider';
import { useAllowed } from '../services/queries';
import { chatStore, useChat, type ChatMessage } from '../contexte/assistantStore';
import { cancelCurrent, reopenAction, resumeTask, sendMessage } from '../services/assistantRunner';
import { resolveAction } from '../services/assistantActions';

const SUGGESTIONS = [
  "Affiche les commandes en échec aujourd'hui",
  'Que faire après un contrôle non conforme ?',
  'Montre-moi les demandes de réparation sans proposition',
  'Prépare un brouillon d\'achat avec 2000 € de budget',
];

const STATE_LABEL: Record<string, string> = {
  AZURE_READY: 'Azure prêt', AZURE_UNVERIFIED: 'Azure configuré, non vérifié', AZURE_DEGRADED: 'Azure dégradé : secours local', LOCAL_STARTING: 'Modèle local en démarrage',
  LOCAL_READY: 'Mode local', UNAVAILABLE: 'Assistant indisponible',
};
const ACTION_TONE = { authorized: 'info', executed: 'success', failed: 'danger', cancelled: 'neutral', proposed: 'neutral', sent: 'info' } as const;
const ACTION_LABEL: Record<string, string> = { authorized: 'autorisée', executed: 'exécutée', failed: 'échec', cancelled: 'annulée', proposed: 'proposée', sent: 'envoyée' };

function ProviderStatus() {
  const api = useApi();
  const q = useQuery({ queryKey: ['assistant-status'], refetchInterval: 15_000, retry: false, queryFn: () => api.assistantStatus() });
  if (q.isLoading) return <LoadingList rows={1} testID="assistant-status-loading" />;
  if (q.isError) return <ErrorState testID="assistant-status-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  const s = q.data!;
  const azTone = s.azure.state === 'READY' ? 'success' : s.azure.configured ? 'warning' : 'neutral';
  return (
    <View testID="assistant-status" style={{ gap: spacing.sm }}>
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
        <Badge testID="assistant-state" label={STATE_LABEL[s.state] ?? s.state} tone={s.state === 'UNAVAILABLE' ? 'danger' : s.state === 'AZURE_READY' ? 'success' : 'info'} />
        <Badge testID="badge-azure" label={`Azure : ${s.azure.state === 'NOT_CONFIGURED' ? 'non configuré' : s.azure.state === 'UNVERIFIED' ? 'non vérifié' : s.azure.state === 'READY' ? 'prêt' : s.azure.state}`} tone={azTone} />
        <Badge testID="badge-local" label={`Llama local : ${s.local.ready ? 'prêt' : s.local.state === 'MODEL_MISSING' ? 'modèle absent' : 'injoignable'}`} tone={s.local.ready ? 'success' : 'danger'} />
        {s.local.capabilities && (s.local.capabilities as { tool_calling?: boolean }).tool_calling !== undefined
          ? <Badge label={(s.local.capabilities as { tool_calling?: boolean }).tool_calling ? 'appel d\'outils testé' : 'appel d\'outils non fonctionnel'} tone={(s.local.capabilities as { tool_calling?: boolean }).tool_calling ? 'success' : 'warning'} /> : null}
      </View>
      {s.azure.detail && s.azure.state !== 'READY' ? <Text variant="caption" muted testID="azure-detail">Azure : {s.azure.detail}</Text> : null}
      {(s as unknown as { extras?: { name: string; state: string; allowed_data_classes: string[]; tokens_today: number; daily_token_cap: number | null; capabilities?: { tool_calling?: boolean } }[] }).extras?.map((e) => (
        <Text key={e.name} variant="caption" muted testID={`extra-${e.name}`}>
          {e.name} : {e.state === 'NOT_CONFIGURED' ? 'non configuré' : e.state === 'READY' ? 'prêt' : e.state.toLowerCase()} · données admises : {e.allowed_data_classes.join(', ')} · appel d'outils : {e.capabilities?.tool_calling === true ? 'testé' : 'non démontré'}{e.daily_token_cap ? ` · ${e.tokens_today}/${e.daily_token_cap} jetons aujourd'hui` : ''}
        </Text>
      ))}
    </View>
  );
}

function SourceLine({ s }: { s: Record<string, unknown> }) {
  const doc = s.document_id ? `${String(s.document_id)} v${String(s.version ?? '?')}${s.section ? ` — ${String(s.section)}` : ''}` : null;
  const api = s.api ? `${String(s.api)}${s.fetched_at ? ` · ${new Date(String(s.fetched_at)).toLocaleTimeString(displayLocale())}` : ''}` : null;
  if (!doc && !api) return null;
  return <Text variant="caption" muted testID={doc ? 'source-document' : 'source-api'}>• {doc ?? api}</Text>;
}

function Bubble({ m }: { m: ChatMessage }) {
  const api = useApi();
  const [open, setOpen] = useState(false);
  if (m.role === 'user') {
    return <View style={{ alignSelf: 'flex-end', maxWidth: '90%' }}><Card testID="msg-user" style={{ backgroundColor: colors.surfaceAlt }}><Text>{m.text}</Text></Card></View>;
  }
  const running = m.state === 'running';
  return (
    <View style={{ alignSelf: 'flex-start', maxWidth: '100%', width: '100%' }}>
      <Card testID="msg-assistant" style={{ gap: spacing.sm }}>
        <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
          {m.provider ? <Badge testID="msg-provider" label={m.provider === 'azure' ? 'Azure Foundry' : m.provider === 'local' ? 'Llama local' : m.provider === 'azure2' ? 'Azure (second déploiement)' : m.provider === 'openrouter' ? 'OpenRouter' : m.provider} tone={m.provider === 'local' ? 'info' : 'success'} /> : null}
          {m.degraded ? <Badge testID="msg-degraded" label="Mode dégradé" tone="warning" /> : null}
          {running ? <Badge label="En cours…" tone="info" /> : null}
          {m.state === 'failed' ? <Badge label="Échec" tone="danger" /> : null}
          {m.state === 'partial' ? <Badge testID="msg-partial" label="Réponse incomplète" tone="warning" /> : null}
          {m.state === 'awaiting_approval' ? <Badge testID="msg-awaiting" label="Validation requise" tone="warning" /> : null}
          {m.state === 'interrupted' ? <Badge testID="msg-interrupted" label="Interrompue" tone="warning" /> : null}
          {m.cached ? <Badge testID="msg-cached" label="Réponse en cache (documentaire)" tone="neutral" /> : null}
        </View>
        {running && !m.text ? (
          <View testID="msg-progress" style={{ gap: 2 }}>{(m.steps ?? []).slice(-3).map((s, i) => <Text key={i} variant="caption" muted>{s.label}</Text>)}</View>
        ) : <Text testID="msg-text" selectable>{m.text || '—'}</Text>}
        {m.limits?.length ? <Text variant="caption" muted testID="msg-limits">{m.limits.join(' · ')}</Text> : null}
        {m.sources?.length ? <View style={{ gap: 2 }}><Text variant="small" style={{ fontWeight: '700' }}>Sources</Text>{m.sources.map((s, i) => <SourceLine key={i} s={s} />)}</View> : null}
        {m.actions?.length ? (
          <View style={{ gap: spacing.sm }}>
            <Text variant="small" style={{ fontWeight: '700' }}>Actions d'interface</Text>
            {m.actions.map((a) => {
              const r = resolveAction(a);
              return (
                <View key={a.action_id} testID="ui-action" style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
                  <Badge testID="ui-action-state" label={ACTION_LABEL[a.state] ?? a.state} tone={ACTION_TONE[a.state as keyof typeof ACTION_TONE] ?? 'neutral'} />
                  <Text variant="small" style={{ flexShrink: 1 }}>{r.ok ? r.label : `Action non reconnue (${r.reason})`}</Text>
                  {r.ok ? <Button testID="ui-action-reopen" label="Rouvrir" variant="ghost" onPress={() => reopenAction(a)} /> : null}
                </View>
              );
            })}
          </View>
        ) : null}
        {m.steps?.length && !running ? (
          <View style={{ gap: 2 }}>
            <Button testID="toggle-steps" label={open ? 'Masquer les étapes' : `Voir les étapes (${m.steps.length})`} variant="ghost" onPress={() => setOpen(!open)} />
            {open ? m.steps.map((s, i) => <Text key={i} variant="caption" muted testID="step">{s.label}</Text>) : null}
          </View>
        ) : null}
        {m.state === 'interrupted' && m.taskId ? <Button testID="assistant-resume" label="Reprendre la tâche" variant="secondary" onPress={() => void resumeTask(api, m.id, m.taskId!)} /> : null}
        {running ? <Button testID="assistant-cancel" label="Annuler" variant="ghost" onPress={() => void cancelCurrent(api)} /> : null}
      </Card>
    </View>
  );
}

export default function AssistantPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const api = useApi();
  const allowed = useAllowed('assistant.use');
  const chat = useChat();
  const [text, setText] = useState('');
  if (!allowed) return <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg }}><PageHeader title="Assistant" /><NoRight what="Réservé aux équipes internes." /></ScrollView>;

  const submit = (t: string) => { if (t.trim() && !chat.busy) { setText(''); void sendMessage(api, t); } };
  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 900, width: '100%', alignSelf: 'center' }} keyboardShouldPersistTaps="handled">
      <PageHeader title="Assistant" subtitle="Questions sur les commandes, réparations, stocks et procédures. Il agit avec VOS droits et cite ses sources." />
      <Card style={{ gap: spacing.sm }}><ProviderStatus /></Card>
      <Notice tone="info" testID="assistant-disclaimer">Le modèle peut se tromper : vérifiez les chiffres dans les sources citées. Il ne peut ni approuver, ni exécuter un achat, ni contourner un refus d'accès.</Notice>

      <AssistantHistory queryKey="staff" busy={chat.busy} currentId={chat.conversationId} load={() => api.assistantConversations()} onNew={() => chatStore.reset()}
        onPick={async (id) => { const c = await api.assistantConversation(id); chatStore.load(id, c.messages); }}
        newWindowUrl={typeof window !== 'undefined' ? `${window.location.origin}/assistant` : undefined} />

      {chat.messages.length === 0 ? (
        <Card style={{ gap: spacing.sm }} testID="assistant-suggestions">
          <Text variant="heading">Essayez</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
            {SUGGESTIONS.map((s) => <Button key={s} label={s} variant="secondary" onPress={() => submit(s)} />)}
          </View>
        </Card>
      ) : <View style={{ gap: spacing.md }} testID="assistant-thread">{chat.messages.map((m) => <Bubble key={m.id} m={m} />)}</View>}

      <Card style={{ gap: spacing.sm }}>
        <TextField testID="assistant-input" label="Votre demande" value={text} onChangeText={setText} multiline maxLength={4000} placeholder="Ex. : montre-moi les dossiers sans proposition" onSubmitEditing={() => submit(text)} />
        <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
          <Button testID="assistant-send" label={chat.busy ? 'Réponse en cours…' : 'Envoyer'} disabled={chat.busy || !text.trim()} loading={chat.busy} onPress={() => submit(text)} />
        </View>
      </Card>
    </ScrollView>
  );
}
