#!/usr/bin/env node
/**
 * Textes d'interface français présents dans le code des deux applications et du paquet partagé, et couverture du dictionnaire anglais.
 *
 *     node scripts/i18n_extract.mjs            # résumé de couverture
 *     node scripts/i18n_extract.mjs --missing  # phrases sans traduction (une par ligne, au format JSON)
 *
 * Heuristique : textes JSX, et chaînes ou gabarits qui ressemblent à une phrase (accent, ou mot suivi d'une espace, ou mot capitalisé placé dans un libellé).
 * Les gabarits (`${x}`) sont rapportés avec « {} » à la place de la valeur : ils se traduisent par un motif.
 */
import { createRequire } from 'node:module';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(join(ROOT, 'package.json'));
const ts = require('typescript');
const DIRS = ['Frontend/apps/customer/src', 'Frontend/apps/customer/app', 'Frontend/apps/admin/src', 'Frontend/apps/admin/app', 'Frontend/packages/ui/src', 'Frontend/packages/design-tokens/src', 'Frontend/packages/api-client/src'];
const LABEL_KEYS = new Set(['label', 'title', 'hint', 'text', 'placeholder', 'accessibilityLabel', 'what', 'why', 'note', 'tagline', 'shortLabel', 'name', 'short', 'caption', 'description', 'group', 'message', 'detail', 'search']);
const SKIP_KEYS = new Set(['testID', 'testid', 'id', 'key', 'href', 'icon', 'pathname', 'variant', 'tone', 'accessibilityRole', 'role', 'style', 'from', 'path', 'queryKey', 'keyboardType', 'returnKeyType', 'autoCapitalize']);

const files = [];
const walk = (d) => { for (const f of readdirSync(d)) { const p = join(d, f); if (statSync(p).isDirectory()) { if (!['node_modules', 'locales', '__tests__'].includes(f)) walk(p); } else if (/\.tsx?$/.test(f) && !/\.(test|d)\.tsx?$/.test(f)) files.push(p); } };
DIRS.forEach((d) => { try { walk(join(ROOT, d)); } catch { /* dossier absent */ } });

const French = /[àâçéèêëîïôûùüÿœÀÂÇÉÈÊÔ’]|(^|\s)(le|la|les|un|une|des|du|de|et|ou|à|en|pour|sur|par|avec|sans|aucun|aucune|votre|vos|mes|cette|ce|est|sont|pas|plus)(\s|$)/i;
const looksLikeText = (s, key) => {
  const v = s.trim();
  if (/via (Wikimedia Commons|Flickr)|^CC BY|^navigation émise$|sur (ivoire|carte|puce)|non-texte|bouton principal|sur carte sélectionnée|^\(tabs\)$|^(Enter|Escape|Tab|signedIn|System|Courier|Georgia|English|Français)\b|^Georgia/.test(v)) return false;
  if (v.length < 2 || !/[a-zà-ÿ]{2}/i.test(v)) return false;
  if (/^[a-z0-9_.\-/:#?=&%{}]+$/.test(v) || /^[A-Z0-9_\-]+$/.test(v) || /^(https?:|\/|#|rgb|--|\d+(px|%|ms)?$)/.test(v)) return false;
  if (/\b(query|mutation)\s*[({]|\{\s*[a-zA-Z]+\s*\{|^application\/|^image\/|^reloop|^Bearer|solid #|linear-gradient/.test(v)) return false;
  if (key && LABEL_KEYS.has(key)) return true;
  return French.test(v) || /^[A-ZÉÀÂ][a-zà-ÿ’']+([ …:?!.,]|$)/.test(v);
};

const found = new Map();   // phrase -> Set(fichiers)
const add = (s, file, key) => { const v = s.replace(/\s+/g, ' ').trim(); if (looksLikeText(v, key)) { if (!found.has(v)) found.set(v, new Set()); found.get(v).add(file); } };

for (const file of files) {
  const rel = relative(ROOT, file).replace(/\\/g, '/');
  const source = ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true, file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const keyOf = (n) => {
    let p = n.parent;
    while (p && (ts.isConditionalExpression(p) || ts.isParenthesizedExpression(p) || ts.isBinaryExpression(p) || ts.isJsxExpression(p))) p = p.parent;
    if (p && ts.isJsxAttribute(p)) return p.name.getText(source);
    if (p && ts.isPropertyAssignment(p)) return p.name.getText(source).replace(/['"]/g, '');
    return undefined;
  };
  const visit = (n) => {
    if (ts.isImportDeclaration(n) || ts.isExportDeclaration(n) || ts.isTypeNode(n)) return;
    if (ts.isCallExpression(n) && /^(console\.|require$|log\.)/.test(n.expression.getText(source))) return;
    if (ts.isNewExpression(n) && n.expression.getText(source) === 'RegExp') return;
    if (ts.isJsxText(n)) add(n.text, rel, 'text');
    else if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) { const key = keyOf(n); if (!SKIP_KEYS.has(key)) add(n.text, rel, key); }
    else if (ts.isTemplateExpression(n)) {
      const key = keyOf(n);
      if (!SKIP_KEYS.has(key)) add(n.head.text + n.templateSpans.map((s) => '{}' + s.literal.text).join(''), rel, key);
      n.templateSpans.forEach((s) => visit(s.expression));
      return;
    }
    ts.forEachChild(n, visit);
  };
  visit(source);
}

// dictionnaire : transpilé à la volée (avec ses imports relatifs), sans dépendance supplémentaire
const cache = new Map();
const load = (file) => {
  if (!cache.has(file)) {
    const js = ts.transpileModule(readFileSync(file, 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
    const module = { exports: {} };
    new Function('module', 'exports', 'require', js)(module, module.exports, (name) => load(join(dirname(file), `${name}.ts`)));
    cache.set(file, module.exports);
  }
  return cache.get(file);
};
const { EN, EN_PATTERNS } = load(join(ROOT, 'Frontend/packages/ui/src/locales/en.ts'));
const sample = (s) => s.replace(/(?<=[A-Za-zÀ-ÿ])\{\}/g, 's').replace(/\{\}/g, '7');   // une marque de pluriel reste une terminaison, une valeur devient un nombre
const translated = (s) => EN[s] !== undefined || EN_PATTERNS.some((p) => p.test.test(sample(s)));
const all = [...found.keys()].sort((a, b) => a.localeCompare(b, 'fr'));
const missing = all.filter((s) => !translated(s));
const scope = (list, prefix) => list.filter((s) => [...found.get(s)].some((f) => f.startsWith(prefix))).length;

if (process.argv.includes('--missing')) {
  const only = process.argv[process.argv.indexOf('--missing') + 1];
  for (const s of missing) if (!only || only.startsWith('-') || [...found.get(s)].some((f) => f.includes(only))) console.log(JSON.stringify(s));
} else {
  for (const [label, prefix] of [['total', ''], ['boutique', 'Frontend/apps/customer'], ['back-office', 'Frontend/apps/admin'], ['partagé', 'Frontend/packages']]) {
    const n = scope(all, prefix), m = scope(missing, prefix);
    console.log(`${label.padEnd(12)} ${n} phrases, ${n - m} traduites, ${m} restantes`);
  }
}
