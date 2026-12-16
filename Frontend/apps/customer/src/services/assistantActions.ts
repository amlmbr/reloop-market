/**
 * Actions d'interface proposées par l'assistant CLIENT : table FERMÉE route_id -> page de la boutique. Le serveur n'envoie jamais d'URL, seulement un identifiant de route et des
 * paramètres déjà validés ; ce module les retraduit en destination locale et REVALIDE (un identifiant inconnu, un paramètre hors liste ou un type inattendu est refusé).
 * Fonctions pures, sans réseau ni React : testées par `actions.test.ts`.
 */
export interface UiAction { action_id: string; type: string; route_id: string; params?: Record<string, unknown> | null; state: string }
export interface Destination { pathname: string; params: Record<string, string> }
export type Resolved = { ok: true; dest: Destination; label: string } | { ok: false; reason: string };

const CATEGORIES = ['PUMP', 'ELECTRONIC_BOARD', 'MOTOR', 'SENSOR', 'ACCESSORY'];
const SECTORS = ['AUTOMOTIVE', 'AERONAUTICS', 'INDUSTRIAL'];
/** Ajoute les codes du référentiel (chargé par la boutique) à ceux connus d'origine : un code inconnu reste refusé. */
export function knowReferentials(codes: { categories: string[]; sectors: string[] }): void {
  for (const c of codes.categories) if (!CATEGORIES.includes(c)) CATEGORIES.push(c);
  for (const s of codes.sectors) if (!SECTORS.includes(s)) SECTORS.push(s);
}
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const INT = /^[0-9]{1,12}$/;

const onlyKeys = (p: Record<string, unknown>, keys: string[]) => Object.keys(p).every((k) => keys.includes(k));
const isInt = (v: unknown): v is number | string => (typeof v === 'number' && Number.isInteger(v) && v > 0) || (typeof v === 'string' && INT.test(v));

export function resolveAction(a: UiAction): Resolved {
  const p = (a.params ?? {}) as Record<string, unknown>;
  switch (a.route_id) {
    case 'shop_home': return { ok: true, dest: { pathname: '/', params: {} }, label: "l'accueil" };
    case 'shop_cart': return { ok: true, dest: { pathname: '/cart', params: {} }, label: 'votre panier' };
    case 'shop_orders': return { ok: true, dest: { pathname: '/orders', params: {} }, label: 'vos commandes' };
    case 'shop_repairs': return { ok: true, dest: { pathname: '/repairs', params: {} }, label: 'vos demandes de réparation' };
    case 'shop_help': return { ok: true, dest: { pathname: '/help', params: {} }, label: "l'aide" };
    case 'shop_catalog': {
      if (!onlyKeys(p, ['q', 'category', 'sector'])) return { ok: false, reason: 'paramètre inattendu' };
      if (p.category !== undefined && !CATEGORIES.includes(String(p.category))) return { ok: false, reason: 'catégorie inconnue' };
      if (p.sector !== undefined && !SECTORS.includes(String(p.sector))) return { ok: false, reason: 'secteur inconnu' };
      const q = typeof p.q === 'string' ? p.q.slice(0, 60) : undefined;
      return { ok: true, dest: { pathname: '/catalog', params: { ...(q ? { q } : {}), ...(p.category ? { category: String(p.category) } : {}), ...(p.sector ? { sector: String(p.sector) } : {}) } }, label: 'le catalogue' };
    }
    case 'shop_product': {
      if (!onlyKeys(p, ['product_id', 'qty']) || !isInt(p.product_id)) return { ok: false, reason: 'référence invalide' };
      if (p.qty !== undefined && (typeof p.qty !== 'number' || !Number.isInteger(p.qty) || p.qty < 1 || p.qty > 99)) return { ok: false, reason: 'quantité invalide' };
      return { ok: true, dest: { pathname: `/product/${String(p.product_id)}`, params: p.qty !== undefined ? { qty: String(p.qty) } : {} }, label: `la fiche de la référence ${String(p.product_id)}` };
    }
    case 'shop_order_detail': {
      if (!onlyKeys(p, ['order_id']) || !isInt(p.order_id)) return { ok: false, reason: 'numéro de commande invalide' };
      return { ok: true, dest: { pathname: `/order/${String(p.order_id)}`, params: {} }, label: `la commande n° ${String(p.order_id)}` };
    }
    case 'shop_repair_detail': {
      const id = typeof p.repair_id === 'string' && UUID.test(p.repair_id) ? p.repair_id.toLowerCase() : undefined;
      if (!id || !onlyKeys(p, ['repair_id'])) return { ok: false, reason: 'identifiant de dossier invalide' };
      return { ok: true, dest: { pathname: `/repairs/${id}`, params: {} }, label: `le dossier ${id.slice(0, 8)}` };
    }
    case 'shop_repair_new': {
      if (!onlyKeys(p, ['equipment_model', 'category', 'symptom', 'budget_eur'])) return { ok: false, reason: 'paramètre inattendu' };
      if (p.category !== undefined && !CATEGORIES.includes(String(p.category))) return { ok: false, reason: 'catégorie inconnue' };
      if (p.budget_eur !== undefined && (typeof p.budget_eur !== 'number' || !Number.isFinite(p.budget_eur) || p.budget_eur < 0 || p.budget_eur > 200000)) return { ok: false, reason: 'budget invalide' };
      const str = (v: unknown, max: number) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, max) : undefined);
      const params: Record<string, string> = {};
      const m = str(p.equipment_model, 80); if (m) params.equipment_model = m;
      if (p.category) params.category = String(p.category);
      const s = str(p.symptom, 300); if (s) params.symptom = s;
      if (p.budget_eur !== undefined) params.budget = String(p.budget_eur);
      return { ok: true, dest: { pathname: '/repairs', params: { new: '1', ...params } }, label: 'une demande de réparation préremplie (à relire avant envoi)' };
    }
    default: return { ok: false, reason: `route inconnue : ${a.route_id}` };
  }
}

/** Adresse attendue d'une destination : sert à constater, après navigation, que l'interface est bien là où l'action le demandait. */
export function expectedUrl(d: Destination): string {
  const q = new URLSearchParams(d.params).toString();
  return d.pathname + (q ? `?${q}` : '');
}

export function matchesLocation(d: Destination, pathname: string, search: string): boolean {
  const norm = (s: string) => (s.length > 1 ? s.replace(/\/+$/, '') : s);
  if (norm(pathname) !== norm(d.pathname)) return false;
  const got = new URLSearchParams(search);
  return Object.entries(d.params).every(([k, v]) => got.get(k) === v);
}
