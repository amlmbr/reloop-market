/**
 * Motifs de traduction. Dans la phrase française : « {} » marque une valeur, « {#} » une valeur qui commence par un chiffre ; « {0} », « {1} »… la replacent dans la phrase anglaise
 * (dans l'ordre voulu, certaines peuvent être omises). Deux garde-fous évitent qu'un motif court abîme une phrase sans rapport : une marque de pluriel (« catégorie{} ») n'accepte
 * qu'une terminaison, et un motif qui compte (« {} alerte{}… ») exige un nombre. Fichier sans dépendance, testé par `apps/customer/src/services/translate.test.ts`.
 */
export type Translate = (text: string) => string;
export interface Pattern { test: RegExp; out: (groups: string[], again: Translate) => string }

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const SUFFIX = '((?:s|x|e|es)?)';
const NUMBER = '(\\d[\\d\\s.,]*?)';
const STARTS_WITH_DIGIT = '(\\d[\\s\\S]*?)';
const ANY = '([\\s\\S]*?)';

export function compile(entries: readonly (readonly [string, string])[], words: Record<string, string>): Pattern[] {
  const literal = (s: string) => s.replace(/\{#?\}/g, '').length;
  return [...entries]
    .sort((a, b) => literal(b[0]) - literal(a[0]))   // le motif le plus précis d'abord
    .map(([fr, en]) => {
      const parts = fr.split(/(\{#?\})/);
      const used = new Set([...en.matchAll(/\{(\d+)\}/g)].map((m) => Number(m[1])));
      let index = -1;
      const source = parts.map((part, i) => {
        if (part !== '{}' && part !== '{#}') return escape(part);
        index += 1;
        if (part === '{#}') return STARTS_WITH_DIGIT;
        const before = parts[i - 1] ?? '';
        if (/[A-Za-zÀ-ÿ]$/.test(before) && !used.has(index)) return SUFFIX;                       // marque de pluriel
        const counts = i === 1 && before === '' && /^ \S+(\{\}|\(s\))/.test(parts.slice(2, 4).join(''));
        return counts ? NUMBER : ANY;
      }).join('');
      return {
        test: new RegExp(`^${source}$`),
        out: (groups: string[], again: Translate) => en.replace(/\{(\d+)\}/g, (_, i) => { const v = groups[Number(i)] ?? ''; return words[v] ?? again(v); }),
      };
    });
}

/**
 * Traduit une phrase : entrée exacte, puis motif ; à défaut, une suite « A · B · C » est traduite élément par élément. Les espaces de bord sont conservés.
 * Ce qui n'est pas reconnu reste en français (jamais de traduction à l'exécution).
 */
export function translate(text: string, exact: Record<string, string>, patterns: readonly Pattern[]): string {
  const core = text.trim();
  if (!core) return text;
  const again: Translate = (v) => (v.length < text.length ? translate(v, exact, patterns) : v);
  const put = (done: string) => text.replace(core, () => done);
  if (exact[core] !== undefined) return put(exact[core]);
  const items = core.includes(' · ') ? core.split(' · ') : [];
  const each = items.map(again);
  if (items.length && each.every((v, i) => v !== items[i])) return put(each.join(' · '));   // toute la suite est connue
  for (const { test, out } of patterns) {
    const m = test.exec(core);
    if (m) return put(out(m.slice(1), again));
  }
  return items.length ? put(each.join(' · ')) : text;
}
