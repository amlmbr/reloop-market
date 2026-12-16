/**
 * Actions d'interface proposées par l'assistant : table FERMÉE route_id -> page du back-office. Le serveur n'envoie jamais d'URL, seulement un identifiant de route
 * et des paramètres déjà validés ; ce module les retraduit en destination locale et REVALIDE (défense en profondeur : un identifiant inconnu ou un paramètre hors liste
 * est refusé, l'accusé renvoyé est « failed »). Fonctions pures, sans réseau ni React : testées par `assistantActions.test.ts`.
 */
export interface UiAction { action_id: string; type: string; route_id: string; params?: Record<string, unknown>; state: string }

export interface Destination { pathname: string; params: Record<string, string> }
export type Resolved = { ok: true; dest: Destination; label: string } | { ok: false; reason: string }

/** Statuts que la page Commandes sait filtrer (mêmes que `ui_routes.UI_ORDER_STATUSES` côté serveur) : jamais un filtre silencieusement ignoré. */
export const ORDER_STATUSES = ['PENDING', 'PAYMENT_PENDING', 'PAID', 'PREPARING', 'SHIPPED', 'DELIVERED', 'PAYMENT_FAILED', 'CANCELLED'];
const REPAIR_STATUSES = ['SUBMITTED', 'MATCHED', 'NO_MATCH', 'ACCEPTED', 'COMPLETED', 'CANCELLED'];
const CATEGORIES = ['PUMP', 'ELECTRONIC_BOARD', 'MOTOR', 'SENSOR', 'ACCESSORY'];
/** Ajoute les catégories du référentiel (chargé par l'application) à celles connues d'origine : une catégorie inconnue reste refusée. */
export function knowReferentials(codes: { categories: string[] }): void {
  for (const c of codes.categories) if (!CATEGORIES.includes(c)) CATEGORIES.push(c);
}
export const PERIODS = ['today', 'yesterday', '7d', '30d'] as const;
export type Period = (typeof PERIODS)[number];
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const PERIOD_LABEL: Record<Period, string> = { today: "aujourd'hui", yesterday: 'hier', '7d': '7 derniers jours', '30d': '30 derniers jours' };
export const periodLabel = (p: string) => PERIOD_LABEL[p as Period] ?? p;

/** Date civile Europe/Paris d'un instant, sous forme AAAA-MM-JJ (sans dépendre du fuseau de l'appareil). */
function parisDate(t: Date): string {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(t);
  const g = (k: string) => parts.find((p) => p.type === k)!.value;
  return `${g('year')}-${g('month')}-${g('day')}`;
}

/** Décalage Europe/Paris -> UTC (en minutes) valable à l'instant donné (gère l'heure d'été). */
function parisOffsetMinutes(t: Date): number {
  const f = new Intl.DateTimeFormat('en-US', { timeZone: 'Europe/Paris', hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' }).formatToParts(t);
  const g = (k: string) => Number(f.find((p) => p.type === k)!.value);
  return (Date.UTC(g('year'), g('month') - 1, g('day'), g('hour'), g('minute'), g('second')) - Math.floor(t.getTime() / 1000) * 1000) / 60000;
}

/** Minuit Europe/Paris du jour civil `ymd` (+ `plusDays`), exprimé en UTC. */
function parisMidnightUtc(ymd: string, plusDays: number): Date {
  const [y, m, d] = ymd.split('-').map(Number);
  const guess = new Date(Date.UTC(y, m - 1, d + plusDays, 0, 0, 0));
  const off = parisOffsetMinutes(new Date(guess.getTime() - 3600_000 * 1)); // décalage juste avant minuit local : évite l'ambiguïté du changement d'heure
  return new Date(guess.getTime() - off * 60_000);
}

/** Bornes UTC [from, to[ d'une période exprimée en jours civils Europe/Paris — même règle que l'assistant côté serveur. */
export function periodBounds(period: Period, now: Date = new Date()): { from: string; to: string } {
  const today = parisDate(now);
  const span: Record<Period, [number, number]> = { today: [0, 1], yesterday: [-1, 0], '7d': [-6, 1], '30d': [-29, 1] };
  const [a, b] = span[period];
  return { from: parisMidnightUtc(today, a).toISOString().replace('.000Z', 'Z'), to: parisMidnightUtc(today, b).toISOString().replace('.000Z', 'Z') };
}

function pick(params: Record<string, unknown> | undefined, name: string, allowed?: readonly string[]): string | undefined {
  const v = params?.[name];
  if (v === undefined || v === null || v === '') return undefined;
  if (typeof v !== 'string') return undefined;
  if (allowed && !allowed.includes(v)) return undefined;
  return v;
}

/** Adresse attendue d'une destination (chemin + paramètres) : sert à CONFIRMER, après navigation, que l'interface est bien là où l'action le demandait. */
export function expectedUrl(d: Destination): string {
  const q = new URLSearchParams(d.params).toString();
  return d.pathname + (q ? `?${q}` : '');
}

/** Vrai si l'adresse réellement atteinte (pathname + search) correspond à la destination : même chemin et TOUS les paramètres attendus avec leur valeur exacte. */
export function matchesLocation(d: Destination, pathname: string, search: string): boolean {
  const norm = (s: string) => (s.length > 1 ? s.replace(/\/+$/, '') : s);
  if (norm(pathname) !== norm(d.pathname)) return false;
  const got = new URLSearchParams(search);
  return Object.entries(d.params).every(([k, v]) => got.get(k) === v);
}

/**
 * Traduit une action autorisée par le serveur en destination du back-office. Retourne `ok:false` (et donc un accusé « failed ») pour toute route ou tout paramètre inconnu :
 * l'interface n'exécute JAMAIS ce qu'elle ne sait pas expliquer.
 */
export function resolveAction(a: UiAction): Resolved {
  const p = a.params ?? {};
  const allowedKeys = (keys: string[]) => Object.keys(p).every((k) => keys.includes(k));
  switch (a.route_id) {
    case 'overview':
      if (!allowedKeys(['section'])) return { ok: false, reason: 'paramètre inattendu' };
      return { ok: true, dest: { pathname: '/', params: pick(p, 'section', ['kpis', 'alerts', 'matches', 'pipeline', 'stock']) ? { section: String(p.section) } : {} }, label: "Vue d'ensemble" };
    case 'orders_list': {
      if (!allowedKeys(['status', 'period'])) return { ok: false, reason: 'paramètre inattendu' };
      const status = pick(p, 'status', ORDER_STATUSES); const period = pick(p, 'period', PERIODS);
      if (p.status !== undefined && !status) return { ok: false, reason: 'statut de commande inconnu' };
      if (p.period !== undefined && !period) return { ok: false, reason: 'période inconnue' };
      return { ok: true, dest: { pathname: '/orders', params: { ...(status ? { status } : {}), ...(period ? { period } : {}) } }, label: 'Commandes' + (status ? ` · ${status}` : '') + (period ? ` · ${periodLabel(period)}` : '') };
    }
    case 'catalog': {
      if (!allowedKeys(['q', 'category'])) return { ok: false, reason: 'paramètre inattendu' };
      const category = pick(p, 'category', CATEGORIES); const q = typeof p.q === 'string' ? p.q.slice(0, 60) : undefined;
      if (p.category !== undefined && !category) return { ok: false, reason: 'catégorie inconnue' };
      return { ok: true, dest: { pathname: '/catalog', params: { ...(q ? { q } : {}), ...(category ? { category } : {}) } }, label: 'Catalogue' };
    }
    case 'logistics': return { ok: true, dest: { pathname: '/logistics', params: {} }, label: 'Logistique' };
    case 'observability': return { ok: true, dest: { pathname: '/observability', params: {} }, label: 'Observabilité' };
    case 'alerts': return allowedKeys([]) ? { ok: true, dest: { pathname: '/alerts', params: {} }, label: 'Alertes' } : { ok: false, reason: 'paramètre inattendu' };
    case 'deliveries': return allowedKeys([]) ? { ok: true, dest: { pathname: '/deliveries', params: {} }, label: 'Livraisons' } : { ok: false, reason: 'paramètre inattendu' };
    case 'repairs_list': {
      if (!allowedKeys(['status'])) return { ok: false, reason: 'paramètre inattendu' };
      const status = pick(p, 'status', REPAIR_STATUSES);
      if (p.status !== undefined && !status) return { ok: false, reason: 'filtre inconnu' };
      return { ok: true, dest: { pathname: '/repairs', params: { ...(status ? { status } : {}) } }, label: 'Réparations' + (status ? ` · ${status}` : '') };
    }
    case 'repair_detail': {
      const id = typeof p.repair_id === 'string' && UUID.test(p.repair_id) ? p.repair_id.toLowerCase() : undefined;
      if (!id || !allowedKeys(['repair_id'])) return { ok: false, reason: 'identifiant de dossier invalide' };
      return { ok: true, dest: { pathname: '/repairs', params: { open: id } }, label: `Dossier ${id.slice(0, 8)}` };
    }
    case 'procurement': {
      if (!allowedKeys(['budget_eur'])) return { ok: false, reason: 'paramètre inattendu' };
      const b = p.budget_eur;
      if (b !== undefined && (typeof b !== 'number' || !Number.isFinite(b) || b < 0 || b > 200000)) return { ok: false, reason: 'budget invalide' };
      return { ok: true, dest: { pathname: '/procurement', params: b === undefined ? {} : { budget: String(b) } }, label: 'Approvisionnements' };
    }
    case 'procurement_draft': {
      const id = typeof p.proposal_id === 'string' && UUID.test(p.proposal_id) ? p.proposal_id.toLowerCase() : undefined;
      if (!id || !allowedKeys(['proposal_id'])) return { ok: false, reason: 'identifiant de brouillon invalide' };
      return { ok: true, dest: { pathname: '/procurement', params: { draft: id } }, label: `Brouillon d'achat ${id.slice(0, 8)}` };
    }
    case 'reports': return allowedKeys([]) ? { ok: true, dest: { pathname: '/reports', params: {} }, label: 'Rapports' } : { ok: false, reason: 'paramètre inattendu' };
    case 'receipts': {
      if (!allowedKeys(['batch_id'])) return { ok: false, reason: 'paramètre inattendu' };
      const id = typeof p.batch_id === 'string' && UUID.test(p.batch_id) ? p.batch_id.toLowerCase() : undefined;
      if (p.batch_id !== undefined && !id) return { ok: false, reason: 'identifiant de lot invalide' };
      return { ok: true, dest: { pathname: '/receipts', params: id ? { batch: id } : {} }, label: id ? `Réception ${id.slice(0, 8)}` : 'Réceptions' };
    }
    default: return { ok: false, reason: `route inconnue : ${a.route_id}` };
  }
}
