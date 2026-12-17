/**
 * Logique PURE de la vue d'ensemble de l'atelier (aucun réseau, aucun React) : fenêtre de période, comptes de dossiers, dossiers récents filtrés par période,
 * liste « À traiter » avec lien vers la vue filtrée correspondante, et classement d'un bloc en « chargement / indisponible / droit absent / période sans données /
 * zéro / données ». Testée par overview.test.ts. Aucun chiffre n'est inventé : chaque entrée vient d'une réponse d'API réelle.
 */
import { displayLocale } from '@reloop/design-tokens';

export const PERIODS = [
  { h: 24, label: '24 heures', long: 'les dernières 24 heures' },
  { h: 24 * 7, label: '7 jours', long: 'les 7 derniers jours' },
  { h: 24 * 30, label: '30 jours', long: 'les 30 derniers jours' },
] as const;
export type PeriodHours = (typeof PERIODS)[number]['h'];
export const periodOf = (hours: number) => PERIODS.find((p) => p.h === hours) ?? PERIODS[2];

/** Fenêtre glissante [now − hours, now[ en millisecondes : celle des indicateurs de commandes ET celle que transmet le lien « Voir les commandes ». */
export function periodWindow(hours: number, now: number): { from: number; to: number } {
  return { from: now - hours * 3600_000, to: now };
}
/** La même fenêtre en instants ISO UTC (paramètres `from` / `to` de la page Commandes et de l'API). */
export function windowIso(hours: number, now: number): { from: string; to: string } {
  const w = periodWindow(hours, now);
  return { from: new Date(w.from).toISOString(), to: new Date(w.to).toISOString() };
}
/** Appartenance DEMI-OUVERTE [from, to[ : exactement la règle SQL de l'API (`created_at >= from AND created_at < to`). */
export const inWindow = (t: number, w: { from: number; to: number }) => t >= w.from && t < w.to;

const dateFr = (t: number) => new Intl.DateTimeFormat(displayLocale(), { timeZone: 'Europe/Paris', day: '2-digit', month: '2-digit', year: 'numeric' }).format(new Date(t));
const dateTimeFr = (t: number) => new Intl.DateTimeFormat(displayLocale(), { timeZone: 'Europe/Paris', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }).format(new Date(t));
/** « du 08/10/2026 au 07/11/2026 » (≤ 24 h : avec les heures). */
export function periodText(hours: number, now: number): string {
  const w = periodWindow(hours, now);
  return hours <= 48 ? `du ${dateTimeFr(w.from)} au ${dateTimeFr(w.to)}` : `du ${dateFr(w.from)} au ${dateFr(w.to)}`;
}

export interface RepairLite { id: string; status: string; equipment_model: string; category?: string | null; additional_categories?: string[]; created_at: string; updated_at?: string }
export const OPEN_REPAIR = ['SUBMITTED', 'MATCHED', 'NO_MATCH', 'ACCEPTED'] as const;

export function repairCounts(items: RepairLite[]): { open: number; byStatus: Record<string, number> } {
  const byStatus: Record<string, number> = {};
  for (const r of items) byStatus[r.status] = (byStatus[r.status] ?? 0) + 1;
  return { open: OPEN_REPAIR.reduce((n, s) => n + (byStatus[s] ?? 0), 0), byStatus };
}

/** Dossiers dont la dernière mise à jour tombe dans la période, du plus récent au plus ancien. */
export function recentRepairs(items: RepairLite[], hours: number, now: number, limit = 6): RepairLite[] {
  const w = periodWindow(hours, now);
  const stamp = (r: RepairLite) => Date.parse(r.updated_at ?? r.created_at);
  return items.filter((r) => { const t = stamp(r); return !Number.isNaN(t) && inWindow(t, w); }).sort((a, b) => stamp(b) - stamp(a)).slice(0, limit);
}

/** Identifiant court et lisible d'un dossier (début de l'UUID, en capitales). */
export const shortId = (id: string) => `#${id.slice(0, 8).toUpperCase()}`;

// ---- états d'un bloc --------------------------------------------------------------------------------------------------------
export type BlockState = 'loading' | 'unavailable' | 'denied' | 'empty-period' | 'zero' | 'data';
/**
 * Distingue les situations qu'un chiffre « 0 » ne doit jamais confondre :
 * `unavailable` = la source n'a pas répondu (jamais affiché comme zéro) ; `denied` = droit absent ; `empty-period` = la période choisie ne contient AUCUNE donnée source ;
 * `zero` = la source répond et la grandeur vaut réellement 0 ; `data` = au moins une valeur.
 */
export function classifyBlock(i: { allowed: boolean; loading: boolean; error: boolean; sourceCount: number | null; value: number | null }): BlockState {
  if (!i.allowed) return 'denied';
  if (i.error) return 'unavailable';
  if (i.loading || i.sourceCount === null) return 'loading';
  if (i.sourceCount === 0) return 'empty-period';
  if (i.value === 0) return 'zero';
  return 'data';
}

// ---- « À traiter » -------------------------------------------------------------------------------------------------------------------
export type SourceState<T> = { state: 'ok'; value: T } | { state: 'unavailable'; why: string } | { state: 'denied' } | { state: 'loading' };
export interface TodoItem {
  id: string; tag: 'Stock' | 'Atelier' | 'Paiement' | 'Entrepôt'; title: string; detail: string; tone: 'danger' | 'warning' | 'info';
  href: { pathname: string; params?: Record<string, string> };
}
export interface TodoSource { id: string; label: string; why: string }

/** Liens vers les vues filtrées : tous les paramètres sont des valeurs de la table fermée des liens profonds (revalidées par la page cible). */
export function todoItems(i: {
  hours: number; now: number;   // `hours` et `now` = la fenêtre RÉELLEMENT affichée ; les liens vers les commandes en reprennent les bornes exactes
  stock: SourceState<{ low: number; zero: number }>;
  repairs: SourceState<{ byStatus: Record<string, number> }>;
  payments: SourceState<{ failed: number }>;
  saturated: SourceState<{ names: string[] }>;
}): { items: TodoItem[]; unavailable: TodoSource[] } {
  const items: TodoItem[] = []; const unavailable: TodoSource[] = [];
  const miss = (id: string, label: string, s: { state: string; why?: string }) => { if (s.state === 'unavailable') unavailable.push({ id, label, why: (s as { why: string }).why }); };
  miss('stock', 'Stock', i.stock); miss('repairs', 'Réparations', i.repairs); miss('payments', 'Paiements', i.payments); miss('saturated', 'Entrepôts', i.saturated);

  if (i.payments.state === 'ok' && i.payments.value.failed > 0) {
    const p = periodOf(i.hours);
    items.push({ id: 'payments', tag: 'Paiement', tone: 'danger', title: `${i.payments.value.failed} paiement${i.payments.value.failed > 1 ? 's' : ''} refusé${i.payments.value.failed > 1 ? 's' : ''}`,
      detail: `Commandes en échec de paiement sur ${p.long}`, href: { pathname: '/orders', params: { status: 'PAYMENT_FAILED', ...windowIso(i.hours, i.now) } } });
  }
  if (i.stock.state === 'ok' && i.stock.value.low > 0) {
    const { low, zero } = i.stock.value;
    items.push({ id: 'stock', tag: 'Stock', tone: zero > 0 ? 'danger' : 'warning', title: `${low} référence${low > 1 ? 's' : ''} sous le seuil`,
      detail: `${zero} en rupture · réassort conseillé`, href: { pathname: '/logistics', params: { section: 'stock', low: '1' } } });
  }
  if (i.saturated.state === 'ok' && i.saturated.value.names.length > 0) {
    items.push({ id: 'saturation', tag: 'Entrepôt', tone: 'warning', title: `${i.saturated.value.names.length} entrepôt${i.saturated.value.names.length > 1 ? 's' : ''} proche${i.saturated.value.names.length > 1 ? 's' : ''} de la saturation`,
      detail: i.saturated.value.names.join(', '), href: { pathname: '/logistics', params: { section: 'warehouses' } } });
  }
  if (i.repairs.state === 'ok') {
    const b = i.repairs.value.byStatus;
    if ((b.MATCHED ?? 0) > 0) items.push({ id: 'matched', tag: 'Atelier', tone: 'info', title: `${b.MATCHED} dossier${b.MATCHED > 1 ? 's' : ''} avec une pièce proposée`, detail: 'Décision attendue : rien n’est réservé sans accord', href: { pathname: '/repairs', params: { status: 'MATCHED' } } });
    if ((b.NO_MATCH ?? 0) > 0) items.push({ id: 'no-match', tag: 'Atelier', tone: 'warning', title: `${b.NO_MATCH} dossier${b.NO_MATCH > 1 ? 's' : ''} sans pièce correspondante`, detail: 'À surveiller : le stock évolue, la recherche se relance', href: { pathname: '/repairs', params: { status: 'NO_MATCH' } } });
    if ((b.SUBMITTED ?? 0) > 0) items.push({ id: 'submitted', tag: 'Atelier', tone: 'warning', title: `${b.SUBMITTED} dossier${b.SUBMITTED > 1 ? 's' : ''} à relancer`, detail: 'La recherche de pièces n’a pas abouti', href: { pathname: '/repairs', params: { status: 'SUBMITTED' } } });
  }
  return { items, unavailable };
}

const ISO_UTC = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?Z$/;
/** Valide les bornes d'un lien profond : instants ISO UTC, fin strictement après le début, 62 jours au plus ; sinon le paramètre est ignoré (jamais appliqué tel quel). */
export function parseWindow(from?: string, to?: string): { from: string; to: string } | undefined {
  if (!from || !to || !ISO_UTC.test(from) || !ISO_UTC.test(to)) return undefined;
  const a = Date.parse(from); const b = Date.parse(to);
  if (Number.isNaN(a) || Number.isNaN(b) || b <= a || b - a > 62 * 86_400_000) return undefined;
  return { from, to };
}
