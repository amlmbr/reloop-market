/**
 * Règles du formulaire « Nouvelle demande de réparation » : fonctions PURES (sans React, sans réseau), testées par `rules.test.ts`.
 * Elles reprennent exactement les règles du serveur (POST /v1/repairs) : au plus 3 catégories complémentaires, sans doublon, différentes de
 * la principale, et une catégorie principale obligatoire dès qu'il y a des complémentaires. Le serveur reste l'autorité ; ces règles évitent
 * l'aller-retour et expliquent le refus au bon endroit.
 */
export const CATEGORIES = ['PUMP', 'ELECTRONIC_BOARD', 'MOTOR', 'SENSOR', 'ACCESSORY'] as const;
export type Category = (typeof CATEGORIES)[number];
export const MAX_EXTRA = 3;
export const MAX_BUDGET_EUROS = 1_000_000;   // le serveur refuse au-delà de 100 000 000 centimes
export const MAX_SYMPTOM = 2000;
export const MAX_SERIAL = 80;

export type Step = 1 | 2 | 3;
export type Field = 'model' | 'serial' | 'category' | 'extra' | 'symptom' | 'budget';
export const STEPS: { step: Step; label: string }[] = [{ step: 1, label: 'Équipement' }, { step: 2, label: 'Pièces' }, { step: 3, label: 'Détails' }];
export const FIELD_STEP: Record<Field, Step> = { model: 1, serial: 1, category: 2, extra: 2, symptom: 3, budget: 3 };

export interface Draft { model: string | null; serial: string; category: Category | null; extra: Category[]; symptom: string; budget: string }
export interface Problem { step: Step; field: Field; message: string }

export const emptyDraft = (model: string | null = null): Draft => ({ model, serial: '', category: null, extra: [], symptom: '', budget: '' });

/** Choix de la pièce principale. « Peu importe » (null) n'est permis que sans complémentaires : il les efface. Une complémentaire devenue principale est retirée de la liste. */
export function selectMain(d: Draft, c: Category | null): Pick<Draft, 'category' | 'extra'> {
  if (c === null) return { category: null, extra: [] };
  return { category: c, extra: d.extra.filter((e) => e !== c) };
}

/** Ajout / retrait d'une complémentaire. Refus (avec raison lisible) : pas de principale, déjà la principale, limite atteinte. */
export function toggleExtra(d: Draft, c: Category): { extra: Category[]; refused?: string } {
  if (!d.category) return { extra: d.extra, refused: "Choisissez d'abord la pièce principale." };
  if (c === d.category) return { extra: d.extra, refused: 'Cette catégorie est déjà la pièce principale.' };
  if (d.extra.includes(c)) return { extra: d.extra.filter((e) => e !== c) };
  if (d.extra.length >= MAX_EXTRA) return { extra: d.extra, refused: `Trois catégories complémentaires au maximum : retirez-en une pour en ajouter une autre.` };
  return { extra: [...d.extra, c] };
}

/** Nombre de catégories du dossier (principale + complémentaires), affiché dans le récapitulatif. */
export const categoryCount = (d: Pick<Draft, 'category' | 'extra'>): number => (d.category ? 1 : 0) + d.extra.length;

export function parseBudget(text: string): { ok: true; cents: number | null } | { ok: false } {
  const t = text.trim();
  if (!t) return { ok: true, cents: null };
  const euros = Number(t.replace(/\s/g, '').replace(',', '.'));
  if (!Number.isFinite(euros) || euros <= 0 || euros > MAX_BUDGET_EUROS) return { ok: false };
  return { ok: true, cents: Math.round(euros * 100) };
}

/** Problèmes de la saisie jusqu'à l'étape `upTo` (incluse) ; chacun dit quelle étape et quel champ corriger. */
export function validate(d: Draft, upTo: Step = 3): Problem[] {
  const out: Problem[] = [];
  if (!d.model) out.push({ step: 1, field: 'model', message: 'Choisissez le modèle de votre équipement.' });
  if (upTo >= 2) {
    if (d.extra.length && !d.category) out.push({ step: 2, field: 'extra', message: "Choisissez d'abord la pièce principale avant d'ajouter des pièces complémentaires." });
    if (d.extra.length > MAX_EXTRA) out.push({ step: 2, field: 'extra', message: 'Trois catégories complémentaires au maximum.' });
    if (new Set(d.extra).size !== d.extra.length) out.push({ step: 2, field: 'extra', message: 'Une catégorie complémentaire ne peut être choisie qu’une fois.' });
    if (d.category && d.extra.includes(d.category)) out.push({ step: 2, field: 'extra', message: 'Une pièce complémentaire doit différer de la pièce principale.' });
  }
  if (upTo >= 3) {
    if (!d.symptom.trim()) out.push({ step: 3, field: 'symptom', message: 'Décrivez la panne.' });
    else if (d.symptom.trim().length > MAX_SYMPTOM) out.push({ step: 3, field: 'symptom', message: `Description trop longue (${MAX_SYMPTOM} caractères au maximum).` });
    if (!parseBudget(d.budget).ok) out.push({ step: 3, field: 'budget', message: `Budget : montant strictement positif attendu (${MAX_BUDGET_EUROS.toLocaleString('fr-FR')} € au maximum).` });
  }
  return out;
}

/** Corps de POST /v1/repairs ; n'envoie `additional_categories` que s'il y a une principale ET des complémentaires. */
export function buildPayload(d: Draft) {
  const b = parseBudget(d.budget);
  return {
    equipment_model: d.model as string,
    equipment_serial: d.serial.trim() || undefined,
    category: d.category ?? undefined,
    additional_categories: d.category && d.extra.length ? d.extra.filter((c) => c !== d.category) : undefined,
    symptom: d.symptom.trim(),
    budget_cents: b.ok && b.cents ? b.cents : undefined,
  };
}

/**
 * Rattache un refus du serveur (message = `detail` du problem+json, p. ex. « body.additional_categories: … » ou « body: Value error, des pièces
 * complémentaires exigent une catégorie principale ») au champ concerné, pour ramener l'utilisateur au bon endroit. `null` : refus non rattachable.
 */
export function fieldFromServerError(status: number, code: string, message: string): Problem | null {
  if (status !== 422 && code !== 'VALIDATION_ERROR') return null;
  const m = message.toLowerCase();
  const at = (field: Field): Problem => ({ step: FIELD_STEP[field], field, message: friendly(field, message) });
  if (m.includes('additional_categories') || m.includes('complémentaire') || m.includes('complementaire')) return at('extra');
  if (m.includes('category') || m.includes('catégorie principale')) return at('category');
  if (m.includes('equipment_model')) return at('model');
  if (m.includes('equipment_serial')) return at('serial');
  if (m.includes('symptom')) return at('symptom');
  if (m.includes('budget')) return at('budget');
  return null;
}

function friendly(field: Field, raw: string): string {
  switch (field) {
    case 'extra': return /au plus|at most|max/i.test(raw) ? 'Trois catégories complémentaires au maximum.' : /principale/i.test(raw) ? "Choisissez d'abord la pièce principale avant d'ajouter des pièces complémentaires." : 'Les pièces complémentaires doivent être sans doublon et différentes de la pièce principale.';
    case 'category': return 'Cette catégorie de pièce n’est pas reconnue : choisissez-en une dans la liste.';
    case 'model': return 'Choisissez le modèle de votre équipement.';
    case 'serial': return 'Numéro de série refusé (80 caractères au maximum).';
    case 'symptom': return 'La description de la panne est refusée : elle doit être renseignée (2 000 caractères au maximum).';
    case 'budget': return `Budget refusé : montant strictement positif attendu (${MAX_BUDGET_EUROS.toLocaleString('fr-FR')} € au maximum).`;
  }
}

/** Rapport de contraste WCAG 2.x entre deux couleurs #RRGGBB (utilisé par les tests de la palette). */
export function contrastRatio(a: string, b: string): number {
  const lum = (hex: string) => {
    const n = parseInt(hex.slice(1), 16);
    const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
