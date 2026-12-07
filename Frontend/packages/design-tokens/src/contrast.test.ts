/** Tests des tokens : contraste WCAG AA de toutes les paires de couleurs utilisées, seuils de largeur. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { breakpointFor, darkColors, darkShell, darkStatus, gradients, lightColors as colors, lightShell as shell, lightStatus as status, motion, themeCss } from './index.ts';

function lum(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
export function ratio(a: string, b: string): number {
  const [l1, l2] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
}

const TEXT_PAIRS: [string, string, string][] = [
  ['ink / bg', colors.ink, colors.bg],
  ['ink / surface', colors.ink, colors.surface],
  ['inkMuted / bg', colors.inkMuted, colors.bg],
  ['inkMuted / surface', colors.inkMuted, colors.surface],
  ['inkMuted / surfaceAlt', colors.inkMuted, colors.surfaceAlt],
  ['accent / surface (liens)', colors.accent, colors.surface],
  ['accent / bg', colors.accent, colors.bg],
  ['onAccent / accent (boutons)', colors.onAccent, colors.accent],
  ['onAccent / accentStrong', colors.onAccent, colors.accentStrong],
  ['accentStrong / accentSoft', colors.accentStrong, colors.accentSoft],
  ['secondaryStrong / surface', colors.secondaryStrong, colors.surface],
  ['secondaryStrong / secondarySoft', colors.secondaryStrong, colors.secondarySoft],
  ['ink / highlight (citron)', colors.ink, colors.highlight],
  ['ink / secondary (teal décor)', colors.ink, colors.secondary],
  ['emberStrong (ambre texte) / bg', colors.emberStrong, colors.bg],
  ['emberStrong (ambre texte) / surface', colors.emberStrong, colors.surface],
  ['ink / mint (menthe)', colors.ink, colors.mint],
  ['accentStrong / mint', colors.accentStrong, colors.mint],
  ['texte sur dégradé thermique (zone jade 1)', gradients.onGradient, gradients.thermal[0]],
  ['texte sur dégradé thermique (zone jade 2)', gradients.onGradient, gradients.thermal[1]],
  ['disabledFg / disabledBg', colors.disabledFg, colors.disabledBg],
  ['texte sur dégradé hero (début)', gradients.onGradient, gradients.hero[0]],
  ['texte sur dégradé hero (fin)', gradients.onGradient, gradients.hero[1]],
  ['texte sur dégradé accent (début)', gradients.onGradient, gradients.accent[0]],
  ['texte sur dégradé accent (fin)', gradients.onGradient, gradients.accent[1]],
  ['texte barre latérale / jade foncé', shell.text, shell.sidebar],
  ['texte secondaire barre latérale / jade foncé', shell.muted, shell.sidebar],
  ['ligne active : texte jade / menthe', shell.onActive, shell.active],
  ['texte / barre du haut', colors.ink, shell.topbar],
  ...Object.entries(status).map(([k, v]) => [`statut ${k}`, v.fg, v.bg] as [string, string, string]),
];

for (const [name, fg, bg] of TEXT_PAIRS) {
  test(`contraste texte AA (≥ 4,5:1) : ${name}`, () => {
    const r = ratio(fg, bg);
    assert.ok(r >= 4.5, `${name} : ${r.toFixed(2)}:1`);
  });
}

test('anneau de focus visible (≥ 3:1) sur les fonds courants', () => {
  for (const bg of [colors.bg, colors.surface]) assert.ok(ratio(colors.focus, bg) >= 3, `focus / ${bg}`);
});

test('bordure des champs (≥ 3:1) sur les fonds courants', () => {
  for (const bg of [colors.bg, colors.surface]) assert.ok(ratio(colors.inputBorder, bg) >= 3, `inputBorder / ${bg}`);
});

test('contour fort (≥ 3:1) sur les fonds courants', () => {
  for (const bg of [colors.bg, colors.surface]) assert.ok(ratio(colors.borderStrong, bg) >= 3, `borderStrong / ${bg}`);
});

test('seuils de largeur : téléphone < 768, tablette 768–1023, bureau ≥ 1024', () => {
  assert.equal(breakpointFor(360), 'phone');
  assert.equal(breakpointFor(767), 'phone');
  assert.equal(breakpointFor(768), 'tablet');
  assert.equal(breakpointFor(1023), 'tablet');
  assert.equal(breakpointFor(1024), 'desktop');
  assert.equal(breakpointFor(1440), 'desktop');
});

test('anneau de focus de la barre latérale (≥ 3:1 sur le jade foncé)', () => {
  assert.ok(ratio(shell.focus, shell.sidebar) >= 3);
});

test('durées partagées : contrôles 120–160 ms, panneaux 180–260 ms', () => {
  assert.ok(motion.control >= 120 && motion.control <= 160);
  assert.ok(motion.panel >= 180 && motion.panel <= 260);
  assert.ok(motion.drawer >= 180 && motion.drawer <= 260);
});


// ---- thème SOMBRE : mêmes exigences WCAG AA que le thème clair --------------------------------------------------------------------------------------
const D = darkColors;
const DARK_PAIRS: [string, string, string][] = [
  ['ink / bg', D.ink, D.bg], ['ink / surface', D.ink, D.surface], ['ink / surfaceAlt', D.ink, D.surfaceAlt],
  ['inkMuted / bg', D.inkMuted, D.bg], ['inkMuted / surface', D.inkMuted, D.surface], ['inkMuted / surfaceAlt', D.inkMuted, D.surfaceAlt],
  ['accentStrong / bg (liens)', D.accentStrong, D.bg], ['accentStrong / surface', D.accentStrong, D.surface], ['accentStrong / accentSoft', D.accentStrong, D.accentSoft],
  ['onAccent / accent (boutons)', D.onAccent, D.accent], ['secondaryStrong / surface', D.secondaryStrong, D.surface], ['secondaryStrong / secondarySoft', D.secondaryStrong, D.secondarySoft],
  ['ink / highlight (citron)', '#172033', D.highlight], ['disabledFg / disabledBg', D.disabledFg, D.disabledBg],
  ['emberStrong / bg', D.emberStrong, D.bg], ['emberStrong / surface', D.emberStrong, D.surface], ['ink / mint', D.ink, D.mint],
  ['texte barre latérale', darkShell.text, darkShell.sidebar], ['texte secondaire barre latérale', darkShell.muted, darkShell.sidebar],
  ['ligne active', darkShell.onActive, darkShell.active], ['texte / barre du haut', D.ink, darkShell.topbar],
  ...Object.entries(darkStatus).map(([k, v]) => [`statut ${k}`, v.fg, v.bg] as [string, string, string]),
];
for (const [name, fg, bg] of DARK_PAIRS) {
  test(`SOMBRE · contraste texte AA (≥ 4,5:1) : ${name}`, () => {
    const r = ratio(fg, bg);
    assert.ok(r >= 4.5, `${name} : ${r.toFixed(2)}:1`);
  });
}
test('SOMBRE · focus, bordure des champs et contour fort (≥ 3:1) sur les fonds sombres', () => {
  for (const bg of [D.bg, D.surface]) for (const [n, c] of [['focus', D.focus], ['inputBorder', D.inputBorder], ['borderStrong', D.borderStrong]] as const) assert.ok(ratio(c, bg) >= 3, `${n} / ${bg} : ${ratio(c, bg).toFixed(2)}`);
});
test('les deux thèmes définissent exactement les mêmes rôles de couleur, de coque et de statut', () => {
  assert.deepEqual(Object.keys(D).sort(), Object.keys(colors).sort());
  assert.deepEqual(Object.keys(darkShell).sort(), Object.keys(shell).sort());
  assert.deepEqual(Object.keys(darkStatus).sort(), Object.keys(status).sort());
});
test('la feuille CSS expose les variables des deux thèmes (clair par défaut, sombre explicite ou selon le système)', () => {
  const css = themeCss();
  assert.match(css, /:root\{--rl-ink:#172033/);
  assert.match(css, /:root\[data-theme="dark"\]\{--rl-ink:#E9EEF2/);
  assert.match(css, /prefers-color-scheme:dark\)\{:root:not\(\[data-theme\]\)/);
  assert.match(css, /--rl-status-danger-fg:#FCA5A5/);
});
