/** Rapport hebdomadaire du chiffre d'affaires (ADR-035) : formats et règles d'AFFICHAGE (fonctions pures, sans réseau). Le serveur décide des droits et des périodes ; ici on ne fait que présenter. */
import { decimal } from '@reloop/design-tokens';

/** 1234567 -> « 12 345,67 € » (espace ordinaire, comme dans les exports) ; jamais « 0 » pour une valeur inconnue. */
export function euros(cents: number | null | undefined): string {
  if (cents === null || cents === undefined || !Number.isFinite(cents)) return 'n/a';
  const sign = cents < 0 ? '-' : '';
  const abs = Math.abs(Math.trunc(cents));
  const whole = String(Math.floor(abs / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  return `${sign}${whole},${String(abs % 100).padStart(2, '0')} €`;
}

/** « +23,47 % » ; « non défini » quand la semaine précédente est à zéro (jamais un faux « 0 % »). */
export function percent(p: number | null | undefined): string {
  if (p === null || p === undefined || !Number.isFinite(p)) return 'non défini';
  return `${p > 0 ? '+' : ''}${decimal(p.toFixed(2))} %`;
}

export const REQUEST_STATUS_LABEL: Record<string, string> = { PENDING: 'En attente', RUNNING: 'En cours', DONE: 'Terminée', FAILED: 'Échec' };
export const REQUEST_STATUS_TONE: Record<string, 'info' | 'success' | 'warning' | 'danger' | 'neutral'> = { PENDING: 'neutral', RUNNING: 'info', DONE: 'success', FAILED: 'danger' };
export const OUTCOME_LABEL: Record<string, string> = { CREATED: 'Rapport créé', REVISED: 'Révision créée (chiffres modifiés)', UNCHANGED: 'Mêmes chiffres : rien de nouveau, aucun e-mail' };
export const NOTIFICATION_LABEL: Record<string, string> = { SENT: 'Envoyé', FAILED: 'Échec (sera retenté)', NOT_CONFIGURED: 'Aucun destinataire configuré', SKIPPED: 'Non envoyé' };
export const FORMAT_LABEL: Record<string, string> = { pdf: 'PDF', xlsx: 'Excel (XLSX)', csv: 'CSV' };

const pad = (n: number) => String(n).padStart(2, '0');
const isoOf = (d: Date) => `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;

/** Date LOCALE Europe/Paris (AAAA-MM-JJ) d'un instant : la semaine civile se juge en heure de Paris, pas en UTC ni selon le fuseau de l'appareil. */
export function parisDate(now: Date): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit' }).format(now);
}

/** Lundi de la semaine d'une date locale AAAA-MM-JJ (arithmétique sur des dates pures : aucun décalage dû à l'heure d'été). */
export function mondayOf(isoDate: string): string {
  const d = new Date(`${isoDate}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return isoOf(d);
}

export function addDays(isoDate: string, days: number): string {
  const d = new Date(`${isoDate}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return isoOf(d);
}

/** « 23/11/2026 » */
export const frDate = (isoDate: string) => `${isoDate.slice(8, 10)}/${isoDate.slice(5, 7)}/${isoDate.slice(0, 4)}`;

/** Une semaine est terminée quand son lundi suivant (00:00 Paris) est atteint, c'est-à-dire quand la date locale d'aujourd'hui est au moins ce lundi. */
export function isFinishedWeek(mondayIso: string, now: Date = new Date()): boolean {
  return parisDate(now) >= addDays(mondayOf(mondayIso), 7);
}

/** Les `count` dernières semaines TERMINÉES, la plus récente d'abord (la semaine en cours n'est jamais proposée). */
export function finishedWeeks(now: Date = new Date(), count = 8): { value: string; label: string }[] {
  const current = mondayOf(parisDate(now));
  return Array.from({ length: count }, (_, i) => {
    const monday = addDays(current, -7 * (i + 1));
    return { value: monday, label: `Semaine du ${frDate(monday)} au ${frDate(addDays(monday, 6))}` };
  });
}

/** Barres du graphique quotidien : hauteur relative (0 à 1) au plus grand montant NET absolu ; une semaine sans activité donne des barres vides, jamais une division par zéro. */
export function barHeights(values: number[]): number[] {
  const max = Math.max(0, ...values.map((v) => Math.abs(v)));
  return values.map((v) => (max === 0 ? 0 : Math.abs(v) / max));
}

/** Nom du fichier téléchargé (identique à celui du serveur). */
export const reportFileName = (weekLabel: string, revision: number, format: string) => `ca-hebdomadaire-${weekLabel}-rev${revision}.${format}`;
