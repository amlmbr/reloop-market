/**
 * Assistant client : bouton flottant accessible de tout écran connecté (catalogue, fiches, dossiers de réparation) et panneau de dialogue accessible (focus piégé, Échap).
 * Affiche des ÉTATS compréhensibles (analyse, consultation, validation requise, réponse prête, réponse incomplète, échec), les sources avec leur date de lecture et des actions
 * d'interface que le CLIENT confirme d'un clic : l'assistant ne commande, ne paie et ne réserve rien.
 */
import React from 'react';
import { Platform, Pressable, ScrollView, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { AccessibleDialog, AssistantHistory, Badge, Button, Card, Notice, Text, TextField, useBreakpoint, t } from '@reloop/ui';
import { usePathname } from 'expo-router';
import { colors, layout, radii, shadows, spacing, zIndex, displayLocale } from '@reloop/design-tokens';
import { useAuth } from '@reloop/auth';
import { useApi } from '../api/ApiProvider';
import { cancelCurrent, executeAction, sendMessage } from '../services/assistantRunner';
import { resolveAction } from '../services/assistantActions';
import { assistantStore, PHASE_LABEL, useAssistant, type ChatMessage, type Phase } from '../contexte/assistantStore';

const SUGGESTIONS = ['Où en est ma commande ?', 'Mes demandes de réparation', 'Comment fonctionne ReLoop ?', 'Quelle pompe est compatible avec mon équipement ?', 'Aide-moi à préparer une demande de réparation'];
const PHASE_TONE: Record<Phase, 'info' | 'success' | 'warning' | 'danger' | 'neutral'> = { analysing: 'info', consulting: 'info', awaiting_validation: 'warning', done: 'success', incomplete: 'warning', failed: 'danger', cancelled: 'neutral' };
const ACTION_LABEL: Record<string, string> = { authorized: 'à confirmer', executed: 'ouverte', failed: 'échec', cancelled: 'annulée', proposed: 'proposée', sent: 'envoyée' };

function SourceLine({ s }: { s: Record<string, unknown> }) {
  const doc = s.document_id ? `${String(s.document_id)} v${String(s.version ?? '?')}${s.section ? ` — ${String(s.section)}` : ''}` : null;
  const api = s.api ? `${String(s.api)}${s.fetched_at ? ` · lu à ${new Date(String(s.fetched_at)).toLocaleTimeString(displayLocale())}` : ''}` : null;
  if (!doc && !api) return null;
  return <Text variant="caption" muted testID={doc ? 'assistant-source-document' : 'assistant-source-api'}>• {doc ?? api}</Text>;
}

function Bubble({ m }: { m: ChatMessage }) {
  const api = useApi();
  if (m.role === 'user') return <View style={{ alignSelf: 'flex-end', maxWidth: '92%' }}><Card testID="assistant-msg-user" style={{ backgroundColor: colors.surfaceAlt }}><Text>{m.text}</Text></Card></View>;
  const running = m.phase === 'analysing' || m.phase === 'consulting';
  return (
    <Card testID="assistant-msg" style={{ gap: spacing.sm }}>
      {m.phase ? <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}><Badge testID="assistant-phase" label={PHASE_LABEL[m.phase]} tone={PHASE_TONE[m.phase]} />{m.deterministic ? <Badge label="Lecture directe de vos données" tone="neutral" /> : null}</View> : null}
      {m.text ? <Text testID="assistant-text" selectable accessibilityLiveRegion="polite">{m.text}</Text> : running ? <Text muted>{PHASE_LABEL[m.phase!]}</Text> : null}
      {m.limits?.length ? <Text variant="caption" muted testID="assistant-limits">{m.limits.join(' · ')}</Text> : null}
      {m.sources?.length ? <View style={{ gap: 2 }}><Text variant="small" style={{ fontWeight: '700' }}>Sources</Text>{m.sources.map((s, i) => <SourceLine key={i} s={s} />)}</View> : null}
      {m.actions?.length ? (
        <View style={{ gap: spacing.sm }}>
          {m.actions.map((a) => {
            const r = resolveAction({ ...a, params: (a.params ?? {}) as Record<string, unknown> });
            return (
              <View key={a.action_id} testID="assistant-action" style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
                <Badge label={ACTION_LABEL[a.state] ?? a.state} tone={a.state === 'executed' ? 'success' : a.state === 'failed' ? 'danger' : 'warning'} />
                <Text variant="small" style={{ flexShrink: 1 }}>{r.ok ? `Ouvrir ${r.label}` : `Action non reconnue (${r.reason})`}</Text>
                {r.ok && a.state === 'authorized' ? <Button testID="assistant-action-open" label="Ouvrir" variant="secondary" onPress={() => void executeAction(api, a)} accessibilityLabel={`Ouvrir ${r.label}`} /> : null}
              </View>
            );
          })}
        </View>
      ) : null}
      {running ? <Button testID="assistant-cancel" label="Annuler" variant="ghost" onPress={() => void cancelCurrent(api)} /> : null}
    </Card>
  );
}

function Panel() {
  const api = useApi();
  const st = useAssistant();
  const submit = (t: string) => { if (t.trim() && !st.busy) void sendMessage(api, t); };
  return (
    <ScrollView contentContainerStyle={{ gap: spacing.md, padding: 2 }} keyboardShouldPersistTaps="handled" testID="assistant-panel">
      <Notice tone="info" testID="assistant-disclaimer">L'assistant lit le catalogue public et VOS commandes et dossiers. Il ne commande, ne paie et ne réserve rien à votre place ; il peut se tromper : les prix et stocks sont ceux lus à l'heure indiquée.</Notice>
      <AssistantHistory queryKey="customer" busy={st.busy} currentId={st.conversationId} load={() => api.customerAssistantConversations()} onNew={() => assistantStore.reset()}
        onPick={async (id) => { const c = await api.customerAssistantConversation(id); assistantStore.load(id, c.messages); }}
        newWindowUrl={typeof window !== 'undefined' ? `${window.location.origin}/?assistant=new` : undefined} />
      {st.context ? <Text variant="caption" muted testID="assistant-context">Contexte : {st.context}</Text> : null}
      {st.messages.length === 0 ? (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} testID="assistant-suggestions">
          {SUGGESTIONS.map((s) => <Button key={s} label={s} variant="secondary" onPress={() => submit(s)} />)}
        </View>
      ) : <View style={{ gap: spacing.md }} testID="assistant-thread">{st.messages.map((m) => <Bubble key={m.id} m={m} />)}</View>}
      <TextField testID="assistant-input" label="Votre question" value={st.draft} onChangeText={(v) => assistantStore.set({ draft: v })} multiline maxLength={4000} placeholder="Ex. : où en est ma commande ?" />
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        <Button testID="assistant-send" label={st.busy ? 'Réponse en cours…' : 'Envoyer'} disabled={st.busy || !st.draft.trim()} loading={st.busy} onPress={() => submit(st.draft)} />
      </View>
    </ScrollView>
  );
}

/** Hauteur réservée en bas du contenu qui défile pour que le bouton flottant ne masque jamais un élément (pagination, dernier bloc) : bouton + marges. */
export const ASSISTANT_RESERVE = layout.touchTarget + spacing.lg * 2;

/** Bouton flottant + panneau ; visible seulement pour un client connecté (l'assistant lit des données personnelles).
 *  Sur téléphone, la fiche produit porte déjà une barre d'achat FIXE : le bouton flottant s'y retire (le bouton « Demander à l'assistant » de la page reste disponible). */
export function AssistantLauncher() {
  const { status, signIn } = useAuth();
  const st = useAssistant();
  const bp = useBreakpoint();
  const path = usePathname();
  // « Nouvelle fenêtre » : la fenêtre ouverte arrive avec ?assistant=new et affiche directement une conversation vierge.
  React.useEffect(() => {
    if (status === 'signedIn' && typeof window !== 'undefined' && /[?&]assistant=new\b/.test(window.location.search)) { assistantStore.reset(); assistantStore.open(); window.history.replaceState(null, '', window.location.pathname); }
  }, [status]);
  const guest = status === 'signedOut';          // visiteur : le bouton est visible (on voit où poser une question) mais l'assistant lit des données personnelles : il demande de se connecter
  if (status !== 'signedIn' && !guest) return null;
  const hideFloating = bp === 'phone' && path.startsWith('/product/');
  return (
    <>
      {hideFloating ? null : <Pressable testID="assistant-launcher" accessibilityRole="button" accessibilityLabel={t("Ouvrir l'assistant ReLoop")} accessibilityHint="Pose une question sur vos commandes, vos réparations ou le catalogue" onPress={() => assistantStore.open()}
        style={({ pressed }) => ({ position: (Platform.OS === 'web' ? 'fixed' : 'absolute') as 'absolute', right: spacing.lg, bottom: bp === 'phone' ? 88 : spacing.lg, zIndex: zIndex.bar + 1,
          // Téléphone : pastille ronde avec la seule icône (ne masque pas le contenu) ; tablette et bureau : icône + libellé.
          ...(bp === 'phone' ? { width: 56, height: 56, justifyContent: 'center' as const } : { minHeight: layout.touchTarget, paddingHorizontal: spacing.lg, gap: spacing.sm }),
          flexDirection: 'row', alignItems: 'center', borderRadius: radii.pill, backgroundColor: colors.accent, opacity: pressed ? 0.9 : 1, ...shadows.raised })}>
        <Ionicons name="chatbubble-ellipses" size={bp === 'phone' ? 26 : 22} color={colors.onAccent} />
        {bp === 'phone' ? null : <Text style={{ color: colors.onAccent, fontWeight: '700' }}>Assistant</Text>}
      </Pressable>}
      <AccessibleDialog visible={st.open} onClose={() => assistantStore.close()} title="Assistant ReLoop" testID="assistant-dialog">
        {guest ? (
          <View style={{ gap: spacing.md }} testID="assistant-guest">
            <Text>L'assistant répond à vos questions sur le fonctionnement de ReLoop, le catalogue, vos commandes, vos livraisons et vos réparations. Il a besoin de vous connaître pour lire vos données : connectez-vous pour lui poser une question.</Text>
            <Button testID="assistant-signin" label="Se connecter" onPress={() => { assistantStore.close(); void signIn(); }} />
          </View>
        ) : <Panel />}
      </AccessibleDialog>
    </>
  );
}

/** Bouton contextuel (fiche produit, dossier, catalogue) : ouvre l'assistant avec une question préremplie que le client envoie lui-même. */
export function AskAssistantButton({ prompt, context, label = 'Demander à l\'assistant', testID = 'ask-assistant' }: { prompt: string; context: string; label?: string; testID?: string }) {
  const { status } = useAuth();
  if (status !== 'signedIn') return null;
  return <Button testID={testID} label={label} variant="secondary" onPress={() => assistantStore.open(prompt, context)} accessibilityLabel={`${t(label)} : ${t(context)}`} />;
}
