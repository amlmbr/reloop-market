/**
 * Calculs PURS du tableau de bord (aucun appel réseau, aucun effet) : séries temporelles, répartition par statut, entonnoir, carte de chaleur,
 * variation par rapport à la période précédente. Les entrées sont les commandes lues dans l'API ; rien n'est inventé ici.
 * Testés dans analytics.test.ts.
 */
import { displayLocale, decimal } from '@reloop/design-tokens';
export interface OrderLite { id: number; status: string; total_cents: number; created_at: string }

export const PAID = ['PAID', 'PREPARING', 'SHIPPED', 'DELIVERED'];
export const FUNNEL_STEPS: { key: string; label: string; reached: string[] }[] = [
  { key: 'created', label: 'Créées', reached: ['PENDING', 'STOCK_RESERVED', 'PAYMENT_PENDING', 'PAID', 'PREPARING', 'SHIPPED', 'DELIVERED', 'PAYMENT_FAILED', 'CANCELLED', 'COMPENSATION_PENDING'] },
  { key: 'paid', label: 'Payées', reached: PAID },
  { key: 'prepared', label: 'En préparation ou plus', reached: ['PREPARING', 'SHIPPED', 'DELIVERED'] },
  { key: 'shipped', label: 'Expédiées', reached: ['SHIPPED', 'DELIVERED'] },
  { key: 'delivered', label: 'Livrées', reached: ['DELIVERED'] },
];

const HOUR = 3600_000;
const TZ = 'Europe/Paris';

export interface Bucket { start: number; label: string; orders: number; revenue: number }

/** Découpe [now − hours, now] en tranches régulières (1 h si ≤ 48 h, sinon 1 jour) : les tranches vides sont conservées (une courbe ne saute pas de jours). */
export function bucketOrders(orders: OrderLite[], hours: number, now: number): Bucket[] {
  const step = hours <= 48 ? HOUR : 24 * HOUR;
  const end = Math.ceil(now / step) * step;
  const count = Math.max(1, Math.round((hours * HOUR) / step));
  const buckets: Bucket[] = [];
  for (let i = count - 1; i >= 0; i--) {
    const start = end - (i + 1) * step;
    buckets.push({ start, label: formatBucket(start, step), orders: 0, revenue: 0 });
  }
  const first = buckets[0].start;
  for (const o of orders) {
    const t = Date.parse(o.created_at);
    if (Number.isNaN(t) || t < first || t >= end) continue;
    const b = buckets[Math.floor((t - first) / step)];
    b.orders += 1;
    if (PAID.includes(o.status)) b.revenue += o.total_cents;
  }
  return buckets;
}

function formatBucket(ts: number, step: number): string {
  return new Intl.DateTimeFormat(displayLocale(), step === HOUR ? { timeZone: TZ, hour: '2-digit', minute: '2-digit' } : { timeZone: TZ, day: '2-digit', month: '2-digit' }).format(new Date(ts));
}

export interface Kpi { orders: number; revenue: number; average: number | null; paid: number }

export function kpis(orders: OrderLite[]): Kpi {
  const paid = orders.filter((o) => PAID.includes(o.status));
  const revenue = paid.reduce((n, o) => n + o.total_cents, 0);
  return { orders: orders.length, revenue, average: paid.length ? Math.round(revenue / paid.length) : null, paid: paid.length };
}

/** Variation en % par rapport à la période précédente ; `null` si la période précédente est vide (pas de division par zéro, pas de « +∞ % » inventé). */
export function delta(current: number, previous: number): number | null {
  if (previous === 0) return null;
  return Math.round(((current - previous) / previous) * 1000) / 10;
}

/**
 * Sépare une liste lue sur 2 × `hours` en période courante / précédente. Fenêtres DEMI-OUVERTES [début, fin[ comme l'API des commandes
 * (`created_at >= from AND created_at < to`) : une commande exactement à la borne basse est comptée, exactement à la borne haute elle ne l'est pas ;
 * le lien « Voir les commandes » du tableau de bord transmet ces mêmes bornes, donc les deux comptes ne peuvent pas diverger.
 */
export function splitPeriods(orders: OrderLite[], hours: number, now: number): { current: OrderLite[]; previous: OrderLite[] } {
  const cut = now - hours * HOUR;
  const start = cut - hours * HOUR;
  const current: OrderLite[] = [];
  const previous: OrderLite[] = [];
  for (const o of orders) {
    const t = Date.parse(o.created_at);
    if (Number.isNaN(t)) continue;
    if (t >= cut && t < now) current.push(o);
    else if (t >= start && t < cut) previous.push(o);
  }
  return { current, previous };
}

export function statusDistribution(orders: OrderLite[]): { status: string; count: number }[] {
  const m = new Map<string, number>();
  orders.forEach((o) => m.set(o.status, (m.get(o.status) ?? 0) + 1));
  return [...m.entries()].map(([status, count]) => ({ status, count })).sort((a, b) => b.count - a.count || a.status.localeCompare(b.status));
}

/** Entonnoir : chaque étape compte les commandes qui l'ont atteinte (une commande livrée a traversé toutes les étapes). */
export function funnel(orders: OrderLite[]): { key: string; label: string; count: number; rate: number | null }[] {
  const counts = FUNNEL_STEPS.map((s) => ({ key: s.key, label: s.label, count: orders.filter((o) => s.reached.includes(o.status)).length }));
  const first = counts[0].count;
  return counts.map((c) => ({ ...c, rate: first ? Math.round((c.count / first) * 1000) / 10 : null }));
}

const WEEKDAYS = ['lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.'];

/** Carte de chaleur jour de la semaine × heure (Europe/Paris), en commandes créées. */
export function heatmap(orders: OrderLite[]): { rows: string[]; cols: string[]; cells: number[][]; max: number } {
  const cells = WEEKDAYS.map(() => Array.from({ length: 24 }, () => 0));
  const fmt = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, weekday: 'short', hour: '2-digit', hourCycle: 'h23' });
  const idx: Record<string, number> = { Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5, Sun: 6 };
  for (const o of orders) {
    const t = Date.parse(o.created_at);
    if (Number.isNaN(t)) continue;
    const parts = fmt.formatToParts(new Date(t));
    const wd = idx[parts.find((p) => p.type === 'weekday')!.value];
    const hr = Number(parts.find((p) => p.type === 'hour')!.value);
    cells[wd][hr] += 1;
  }
  return { rows: WEEKDAYS, cols: Array.from({ length: 24 }, (_, h) => `${h} h`), cells, max: Math.max(0, ...cells.flat()) };
}

export function formatDelta(d: number | null): string {
  if (d === null) return '—';
  return `${d > 0 ? '+' : d < 0 ? '−' : ''}${decimal(Math.abs(d).toString())} %`;
}
