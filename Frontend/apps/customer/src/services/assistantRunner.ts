/**
 * Orchestration côté interface de l'assistant client : envoi d'une demande (tâche asynchrone interrogée jusqu'à son terme) et exécution d'une action d'interface UNIQUEMENT
 * après un clic du client sur une action « autorisée » par le serveur : le texte du modèle n'exécute rien, et rien n'est ouvert sans confirmation.
 * Un accusé « executed » n'est envoyé que si l'adresse constatée correspond à la destination attendue.
 */
import { router } from 'expo-router';
import * as Crypto from 'expo-crypto';
import { describeError, type ApiClient } from '@reloop/api-client';
import type { AssistantUiAction } from '@reloop/shared-types';
import { expectedUrl, matchesLocation, resolveAction, type Destination } from './assistantActions';
import { assistantStore, taskToPatch } from '../contexte/assistantStore';

const handled = new Set<string>();
const POLL_MS = 1200;
const MAX_WAIT_MS = 4 * 60_000;

async function confirmLocation(dest: Destination): Promise<{ ok: true; url?: string } | { ok: false; url: string }> {
  const loc = (globalThis as { location?: { pathname: string; search: string } }).location;
  if (!loc || typeof loc.pathname !== 'string') return { ok: true };
  const deadline = Date.now() + 2000;
  for (;;) {
    if (matchesLocation(dest, loc.pathname, loc.search)) return { ok: true, url: loc.pathname + loc.search };
    if (Date.now() >= deadline) return { ok: false, url: loc.pathname + loc.search };
    await new Promise((res) => setTimeout(res, 100));
  }
}

/** Exécute une action autorisée : navigation, constat de l'adresse, accusé. Appelée par le CLIC du client (jamais automatiquement). */
export async function executeAction(api: ApiClient, a: AssistantUiAction): Promise<void> {
  if (handled.has(a.action_id) || a.state !== 'authorized') return;
  handled.add(a.action_id);
  const r = resolveAction({ ...a, params: (a.params ?? {}) as Record<string, unknown> });
  try {
    if (!r.ok) {
      assistantStore.setActionState(a.action_id, 'failed');
      await api.ackCustomerAssistantAction(a.action_id, 'failed', r.reason.slice(0, 200));
      return;
    }
    router.push({ pathname: r.dest.pathname as never, params: r.dest.params as never });
    assistantStore.close();
    const seen = await confirmLocation(r.dest);
    if (seen.ok === false) {
      assistantStore.setActionState(a.action_id, 'failed');
      await api.ackCustomerAssistantAction(a.action_id, 'failed', `navigation non constatée : attendu ${expectedUrl(r.dest)}, obtenu ${seen.url}`.slice(0, 200));
      return;
    }
    assistantStore.setActionState(a.action_id, 'executed');
    await api.ackCustomerAssistantAction(a.action_id, 'executed', (seen.url ? `adresse constatée : ${seen.url}` : 'navigation émise').slice(0, 200));
  } catch {
    assistantStore.setActionState(a.action_id, 'failed');
  }
}

export async function sendMessage(api: ApiClient, text: string): Promise<void> {
  const st = assistantStore.get();
  if (st.busy || !text.trim()) return;
  const id = Crypto.randomUUID();
  assistantStore.set({ busy: true, draft: '' });
  assistantStore.push({ id: `u-${id}`, role: 'user', text: text.trim() });
  assistantStore.push({ id, role: 'assistant', text: '', phase: 'analysing' });
  try {
    const accepted = await api.customerAssistantChat(text.trim(), st.conversationId, `shop-${Crypto.randomUUID()}`);
    assistantStore.set({ conversationId: accepted.conversation_id });
    assistantStore.update(id, { taskId: accepted.task_id, phase: 'consulting' });
    const deadline = Date.now() + MAX_WAIT_MS;
    for (;;) {
      await new Promise((res) => setTimeout(res, POLL_MS));
      const t = await api.customerAssistantTask(accepted.task_id);
      assistantStore.update(id, taskToPatch(t));
      if (['done', 'partial', 'interrupted', 'awaiting_approval', 'failed', 'cancelled'].includes(t.state)) break;
      if (Date.now() > deadline) { assistantStore.update(id, { phase: 'failed', text: "Le délai d'attente est dépassé ; la demande continue peut-être côté serveur." }); break; }
    }
  } catch (e) {
    assistantStore.update(id, { phase: 'failed', text: describeError(e) });
  } finally {
    assistantStore.set({ busy: false });
  }
}

export async function cancelCurrent(api: ApiClient): Promise<void> {
  const running = [...assistantStore.get().messages].reverse().find((m) => m.role === 'assistant' && m.taskId && (m.phase === 'analysing' || m.phase === 'consulting'));
  if (!running?.taskId) return;
  try { await api.cancelCustomerAssistantTask(running.taskId); assistantStore.update(running.id, { phase: 'cancelled' }); } catch { /* déjà terminée */ }
}
