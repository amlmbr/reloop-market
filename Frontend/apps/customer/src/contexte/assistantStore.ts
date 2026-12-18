/**
 * État de la conversation de l'assistant client, conservé HORS des composants (survit à la navigation : quand l'assistant ouvre une page, la conversation reste là au retour).
 * Mémoire de l'onglet seulement : aucun stockage local du contenu ; la conversation serveur est conservée 30 jours et supprimable.
 */
import { useSyncExternalStore } from 'react';
import type { AssistantUiAction, CustomerAssistantTask } from '@reloop/shared-types';

export type Phase = 'analysing' | 'consulting' | 'awaiting_validation' | 'done' | 'incomplete' | 'failed' | 'cancelled';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  taskId?: string;
  phase?: Phase;
  sources?: Record<string, unknown>[];
  actions?: AssistantUiAction[];
  limits?: string[];
  deterministic?: boolean;
}

interface State { open: boolean; conversationId?: string; messages: ChatMessage[]; busy: boolean; draft: string; context?: string }

let state: State = { open: false, messages: [], busy: false, draft: '' };
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export const assistantStore = {
  get: () => state,
  subscribe: (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; },
  set(patch: Partial<State>) { state = { ...state, ...patch }; emit(); },
  push(m: ChatMessage) { state = { ...state, messages: [...state.messages, m] }; emit(); },
  update(id: string, patch: Partial<ChatMessage>) { state = { ...state, messages: state.messages.map((m) => (m.id === id ? { ...m, ...patch } : m)) }; emit(); },
  setActionState(actionId: string, s: AssistantUiAction['state']) {
    state = { ...state, messages: state.messages.map((m) => (m.actions ? { ...m, actions: m.actions.map((a) => (a.action_id === actionId ? { ...a, state: s } : a)) } : m)) };
    emit();
  },
  /** Ouvre le panneau, avec au besoin une question préremplie (jamais envoyée sans action de l'utilisateur) et un contexte affiché. */
  open(draft?: string, context?: string) { state = { ...state, open: true, ...(draft !== undefined ? { draft } : {}), ...(context !== undefined ? { context } : {}) }; emit(); },
  close() { state = { ...state, open: false }; emit(); },
  reset() { state = { ...state, messages: [], busy: false, conversationId: undefined, draft: '' }; emit(); },
  /** Rouvre une conversation enregistrée : les messages sont relus du serveur ; la suite de la conversation continue dans la même. */
  load(conversationId: string, msgs: { role: 'user' | 'assistant'; content: string }[]) {
    state = { ...state, conversationId, busy: false, draft: '', messages: msgs.map((m, i) => ({ id: `h-${conversationId}-${i}`, role: m.role, text: m.content, ...(m.role === 'assistant' ? { phase: 'done' as Phase } : {}) })) };
    emit();
  },
};

export const useAssistant = () => useSyncExternalStore(assistantStore.subscribe, assistantStore.get, assistantStore.get);

/** Libellé compréhensible de chaque état (analyse, consultation, validation requise, réussite, échec, réponse incomplète). */
export const PHASE_LABEL: Record<Phase, string> = {
  analysing: 'Analyse de votre demande…', consulting: 'Consultation de vos données et du catalogue…', awaiting_validation: 'Validation requise de votre part',
  done: 'Réponse prête', incomplete: 'Réponse incomplète', failed: 'Échec', cancelled: 'Annulée',
};

/** Convertit une tâche serveur en champs de message : une seule règle de lecture du résultat. */
export function taskToPatch(t: CustomerAssistantTask): Partial<ChatMessage> {
  const r = t.result ?? undefined;
  const actions = ((r?.actions ?? t.actions ?? []) as AssistantUiAction[]);
  const truncated = (r?.limits ?? []).some((l) => /tronqu|incompl/i.test(l));
  let phase: Phase = 'consulting';
  if (t.state === 'queued') phase = 'analysing';
  else if (t.state === 'failed') phase = 'failed';
  else if (t.state === 'cancelled') phase = 'cancelled';
  else if (t.state === 'interrupted') phase = 'incomplete';          // service redémarré pendant la demande : réponse incomplète, à renvoyer
  else if (t.state === 'awaiting_approval') phase = 'awaiting_validation';
  else if (t.state === 'done' || t.state === 'partial') phase = truncated || t.state === 'partial' ? 'incomplete' : actions.some((a) => a.state === 'authorized') ? 'awaiting_validation' : 'done';
  if (t.state === 'interrupted' && !r) return { phase, text: "Votre demande a été interrompue par un redémarrage du service. Renvoyez-la : rien n'a été commandé ni réservé à votre place." };
  return { phase, ...(r ? { text: r.text ?? '', sources: r.sources, actions, limits: r.limits, deterministic: r.mode === 'deterministic' } : {}) };
}
