/**
 * Sous-titres WebVTT lus par l'application elle-même : fonctions PURES (analyse du fichier, repère de la ligne active). Le lecteur natif (expo-video) n'affiche pas les pistes
 * externes de la même façon sur Android, iOS et web : l'application superpose donc le texte, synchronisé sur le temps de lecture, avec un seul code (React Native pur).
 */
export interface Cue { start: number; end: number; text: string }

/** `HH:MM:SS.mmm` ou `MM:SS.mmm` -> secondes ; NaN si le format est invalide. */
export function parseTimestamp(s: string): number {
  const m = /^(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})$/.exec(s.trim());
  return m ? Number(m[1] ?? 0) * 3600 + Number(m[2]) * 60 + Number(m[3]) + Number(m[4]) / 1000 : Number.NaN;
}

/** Analyse un fichier WebVTT : ignore l'en-tête, les NOTE et les blocs invalides ; les lignes d'un même bloc sont jointes par un espace. */
export function parseVtt(text: string): Cue[] {
  const cues: Cue[] = [];
  for (const block of text.replace(/\r\n/g, '\n').split(/\n{2,}/)) {
    const lines = block.split('\n').map((l) => l.trim()).filter(Boolean);
    const at = lines.findIndex((l) => l.includes('-->'));
    if (at < 0 || lines[0].startsWith('NOTE')) continue;
    const [a, b] = lines[at].split('-->').map((x) => x.trim().split(/\s+/)[0]);
    const start = parseTimestamp(a);
    const end = parseTimestamp(b);
    const body = lines.slice(at + 1).join(' ').replace(/<[^>]+>/g, '').trim();
    if (Number.isFinite(start) && Number.isFinite(end) && end > start && body) cues.push({ start, end, text: body });
  }
  return cues.sort((x, y) => x.start - y.start);
}

/** La ligne à afficher à l'instant `t` (intervalle [début, fin[), ou null. */
export function activeCue(cues: Cue[], t: number): Cue | null {
  return cues.find((c) => t >= c.start && t < c.end) ?? null;
}
