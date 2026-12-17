/** Motifs de traduction : « {} » dans la phrase française marque une valeur ; « {0} », « {1} »… la replacent dans la phrase anglaise (dans l'ordre voulu, certaines peuvent être omises). */
export type Pattern = [RegExp, (match: string, ...groups: (string | number)[]) => string];

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

export function compile(entries: readonly (readonly [string, string])[], words: Record<string, string>): Pattern[] {
  return [...entries]
    .sort((a, b) => b[0].replace(/\{\}/g, '').length - a[0].replace(/\{\}/g, '').length)   // le motif le plus précis d'abord
    .map(([fr, en]) => [
      new RegExp(`^${fr.split('{}').map(escape).join('([\\s\\S]*?)')}$`),
      (_match, ...groups) => en.replace(/\{(\d+)\}/g, (_, i) => { const v = String(groups[Number(i)] ?? ''); return words[v] ?? v; }),
    ]);
}
