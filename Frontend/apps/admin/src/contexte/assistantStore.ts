/**
 * État de la conversation de l'assistant, conservé HORS du composant pour survivre à la navigation : quand l'assistant ouvre une page à la demande de l'utilisateur,
 * la conversation reste là au retour. Mémoire de l'onglet seulement (aucun stockage local de contenu) ; la conversation serveur, elle, est conservée 30 jours.
 */
import { useSyncExternalStore } from 'react';
import type { AssistantTask, AssistantUiAction } from '@reloop/shared-types';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  taskId?: string;
  state?: 'running' | 'done' | 'partial' | 'interrupted' | 'awaiting_approval' | 'failed' | 'cancelled';
  steps?: { type: string; label: string }[];
  sources?: Record<string, unknown>[];
  actions?: AssistantUiAction[];
  provider?: string | null;
  model?: string | null;
  degraded?: boolean;
  cached?: boolean;
  limits?: string[];
}

interface State { conversationId?: string; messages: ChatMessage[]; busy: boolean }

let state: State = { messages: [], busy: false };
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export const chatStore = {
  get: () => state,
  subscribe: (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; },
  set(patch: Partial<State>) { state = { ...state, ...patch }; emit(); },
  push(m: ChatMessage) { state = { ...state, messages: [...state.messages, m] }; emit(); },
  update(id: string, patch: Partial<ChatMessage>) { state = { ...state, messages: state.messages.map((m) => (m.id === id ? { ...m, ...patch } : m)) }; emit(); },
  setActionState(actionId: string, s: AssistantUiAction["state"]) {
    state = { ...state, messages: state.messages.map((m) => (m.actions ? { ...m, actions: m.actions.map((a) => (a.action_id === actionId ? { ...a, state: s } : a)) } : m)) };
    emit();
  },
  reset() { state = { messages: [], busy: false }; emit(); },
  /** Rouvre une conversation enregistrée (messages relus du serveur) ; la suite continue dans la même conversation. */
  load(conversationId: string, msgs: { role: 'user' | 'assistant'; content: string }[]) {
    state = { conversationId, busy: false, messages: msgs.map((m, i) => ({ id: `h-${conversationId}-${i}`, role: m.role, text: m.content, ...(m.role === 'assistant' ? { state: 'done' as const } : {}) })) };
    emit();
  },
};

export const useChat = () => useSyncExternalStore(chatStore.subscribe, chatStore.get, chatStore.get);

/** Convertit une tâche serveur en champs de message (une seule règle de lecture du résultat). */
export function taskToPatch(t: AssistantTask): Partial<ChatMessage> {
  const r = t.result ?? undefined;
  return {
    state: t.state === 'done' ? 'done' : t.state === 'partial' ? 'partial' : t.state === 'awaiting_approval' ? 'awaiting_approval' : t.state === 'interrupted' ? 'interrupted' : t.state === 'failed' ? 'failed' : t.state === 'cancelled' ? 'cancelled' : 'running',
    steps: (t.steps ?? []).map((s) => ({ type: s.type ?? '', label: s.label ?? '' })),
    ...(r ? {
      text: r.text ?? '', sources: r.sources as Record<string, unknown>[] | undefined, actions: r.actions as AssistantUiAction[] | undefined,
      provider: r.provider ?? null, model: r.model ?? null, degraded: r.mode === 'degraded', limits: r.limits, cached: r.mode === 'cached',
    } : {}),
  };
}
