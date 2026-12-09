/**
 * Orchestration côté interface : envoi d'une demande (tâche asynchrone interrogée jusqu'à son terme) et exécution des actions d'interface AUTORISÉES par le serveur.
 * Règles : le texte du modèle n'exécute rien ; seule une action enregistrée par le serveur (état « authorized ») est traduite par la table fermée `resolveAction`,
 * puis l'interface renvoie un accusé (executed / failed). Une action déjà traitée n'est jamais rejouée (même après un re-rendu ou un retour sur la page).
 */
import { router } from 'expo-router';
import * as Crypto from 'expo-crypto';
import { describeError, type ApiClient } from '@reloop/api-client';
import type { AssistantUiAction } from '@reloop/shared-types';
import { expectedUrl, matchesLocation, resolveAction, type Destination } from './assistantActions';
import { chatStore, taskToPatch } from '../contexte/assistantStore';

const handled = new Set<string>();
const POLL_MS = 1500;
const MAX_WAIT_MS = 5 * 60_000;

/** Après `router.push`, attend (≤ 2 s) que l'adresse du navigateur corresponde à la destination. Hors web (pas de `window.location`) : aucune vérification possible, dit explicitement. */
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

export async function executeAction(api: ApiClient, a: AssistantUiAction): Promise<void> {
  if (handled.has(a.action_id) || a.state !== 'authorized') return;
  handled.add(a.action_id);
  const r = resolveAction(a);
  try {
    if (!r.ok) {
      chatStore.setActionState(a.action_id, 'failed');
      await api.ackAssistantAction(a.action_id, 'failed', r.reason.slice(0, 200));
      return;
    }
    router.push({ pathname: r.dest.pathname as never, params: r.dest.params as never });
    const seen = await confirmLocation(r.dest);
    if (seen.ok === false) {                          // l'interface n'est pas là où l'action le demandait : on ne prétend pas avoir exécuté
      chatStore.setActionState(a.action_id, 'failed');
      await api.ackAssistantAction(a.action_id, 'failed', `navigation non constatée : attendu ${expectedUrl(r.dest)}, obtenu ${seen.url}`.slice(0, 200));
      return;
    }
    chatStore.setActionState(a.action_id, 'executed');
    await api.ackAssistantAction(a.action_id, 'executed', (seen.url ? `adresse constatée : ${seen.url}` : 'navigation émise (adresse non vérifiable hors web)').slice(0, 200));
  } catch {
    chatStore.setActionState(a.action_id, 'failed');   // l'accusé n'a pas pu être envoyé : le serveur gardera l'action « authorized » jusqu'à expiration
  }
}

/** Rouvre manuellement une action déjà traitée (bouton « Rouvrir ») : navigation seule, sans nouvel accusé. */
export function reopenAction(a: AssistantUiAction): boolean {
  const r = resolveAction(a);
  if (!r.ok) return false;
  router.push({ pathname: r.dest.pathname as never, params: r.dest.params as never });
  return true;
}

export async function sendMessage(api: ApiClient, text: string): Promise<void> {
  const st = chatStore.get();
  if (st.busy || !text.trim()) return;
  const id = Crypto.randomUUID();
  chatStore.set({ busy: true });
  chatStore.push({ id: `u-${id}`, role: 'user', text: text.trim() });
  chatStore.push({ id, role: 'assistant', text: '', state: 'running', steps: [] });
  try {
    const accepted = await api.assistantChat(text.trim(), st.conversationId, `web-${Crypto.randomUUID()}`);
    chatStore.set({ conversationId: accepted.conversation_id });
    chatStore.update(id, { taskId: accepted.task_id });
    const deadline = Date.now() + MAX_WAIT_MS;
    for (;;) {
      await new Promise((res) => setTimeout(res, POLL_MS));
      const t = await api.assistantTask(accepted.task_id);
      chatStore.update(id, taskToPatch(t));
      if (['done', 'partial', 'interrupted', 'awaiting_approval', 'failed', 'cancelled'].includes(t.state)) {
        for (const a of (t.result?.actions ?? []) as AssistantUiAction[]) await executeAction(api, a);
        break;
      }
      if (Date.now() > deadline) { chatStore.update(id, { state: 'failed', text: "Le délai d'attente est dépassé ; la demande continue peut-être côté serveur." }); break; }
    }
  } catch (e) {
    chatStore.update(id, { state: 'failed', text: describeError(e) });
  } finally {
    chatStore.set({ busy: false });
  }
}

/** Reprise d'une tâche interrompue par un redémarrage : même identifiant de tâche côté serveur, donc aucune écriture déjà faite n'est doublée. */
export async function resumeTask(api: ApiClient, messageId: string, taskId: string): Promise<void> {
  chatStore.update(messageId, { state: 'running', text: '' });
  try {
    await api.resumeAssistantTask(taskId);
    for (;;) {
      await new Promise((res) => setTimeout(res, POLL_MS));
      const t = await api.assistantTask(taskId);
      chatStore.update(messageId, taskToPatch(t));
      if (['done', 'partial', 'interrupted', 'awaiting_approval', 'failed', 'cancelled'].includes(t.state)) {
        for (const a of (t.result?.actions ?? []) as AssistantUiAction[]) await executeAction(api, a);
        break;
      }
    }
  } catch (e) {
    chatStore.update(messageId, { state: 'failed', text: describeError(e) });
  }
}

export async function cancelCurrent(api: ApiClient): Promise<void> {
  const running = [...chatStore.get().messages].reverse().find((m) => m.state === 'running' && m.taskId);
  if (running?.taskId) await api.cancelAssistantTask(running.taskId).catch(() => undefined);
}
