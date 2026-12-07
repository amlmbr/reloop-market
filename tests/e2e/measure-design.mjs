// Mesures de la refonte visuelle (laboratoire, machine locale : ce ne sont PAS des mesures de terrain).
//   node --env-file=../../.env measure-design.mjs <fichier-json-de-sortie>
// 1. axe-core (WCAG 2.0/2.1/2.2 A et AA, sous-ensemble automatisable) sur les écrans de la tranche, à 390 et 1440 px.
// 2. Cibles interactives < 24 px (WCAG 2.5.8) et < 44 px (confort), hors éléments en ligne dans un texte.
// 3. Contraste sur FONDS COMPOSÉS : texte rendu invisible, pixels du fond réellement affiché échantillonnés, pire cas comparé à la couleur du texte.
// 4. Web Vitals en laboratoire (LCP, CLS) sur l'accueil à froid, poids transféré, requêtes d'images ; INP non mesuré ici (nécessite des interactions réelles).
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const AXE = fs.readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8');
const pw = process.env.SEED_USER_PASSWORD;
if (!pw) throw new Error('SEED_USER_PASSWORD absent');
const out = { at: new Date().toISOString(), note: 'laboratoire, machine locale, sans limitation réseau ni CPU', axe: [], targets: [], contrast: [], vitals: [] };
const browser = await chromium.launch();

async function login(page, base, user) {
  await page.goto(base + '/');
  await page.getByTestId(base.endsWith('8081') ? 'home-signin' : 'signin-button').click().catch(async () => { await page.getByRole('button', { name: /connecter/i }).first().click(); });
  await page.locator('#username').fill(user); await page.locator('#password').fill(pw); await page.locator('#kc-login').click();
  await page.waitForURL((u) => u.origin === base, { timeout: 30000 }); await page.waitForTimeout(2500);
}

async function axeRun(page, label, w) {
  await page.addScriptTag({ content: AXE });
  const r = await page.evaluate(async () => {
    const res = await window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }, resultTypes: ['violations', 'incomplete'] });
    const f = (x) => x.map((v) => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length, sample: v.nodes.slice(0, 3).map((n) => n.target.join(' ')) }));
    return { violations: f(res.violations), incomplete: f(res.incomplete) };
  });
  out.axe.push({ screen: label, width: w, ...r });
  console.log('axe', label, w, 'violations:', r.violations.map((v) => `${v.id}×${v.nodes}`).join(', ') || 'aucune', '| à vérifier:', r.incomplete.map((v) => `${v.id}×${v.nodes}`).join(', ') || '-');
}

async function targets(page, label, w) {
  const small = await page.evaluate(() => {
    const sel = 'a[href],button,[role=button],[role=link],input,select,textarea,summary,[tabindex]:not([tabindex="-1"])';
    const res = [];
    for (const e of document.querySelectorAll(sel)) {
      const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
      if (r.width === 0 || r.height === 0 || cs.visibility === 'hidden' || e.closest('[aria-hidden="true"]')) continue;
      if (e.tagName === 'A' && cs.display === 'inline' && e.closest('p,span,li')) continue;      // lien en ligne dans un texte : exception WCAG 2.5.8
      if (r.width < 24 || r.height < 24) res.push({ level: '<24', id: e.getAttribute('data-testid') || e.getAttribute('aria-label') || e.tagName, w: Math.round(r.width), h: Math.round(r.height) });
      else if (r.height < 44 || r.width < 44) res.push({ level: '24-44', id: e.getAttribute('data-testid') || e.getAttribute('aria-label') || e.tagName, w: Math.round(r.width), h: Math.round(r.height) });
    }
    return res;
  });
  out.targets.push({ screen: label, width: w, below24: small.filter((s) => s.level === '<24'), between24and44: small.filter((s) => s.level === '24-44').length });
  console.log('cibles', label, w, '<24px:', small.filter((s) => s.level === '<24').map((s) => `${s.id} ${s.w}x${s.h}`).join(', ') || 'aucune', '| 24–44px:', small.filter((s) => s.level === '24-44').length);
}

const lum = ([r, g, b]) => { const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const parse = (s) => (s.match(/[\d.]+/g) || []).slice(0, 3).map(Number);

async function contrast(page, testid, label, selector) {
  const loc = selector ? page.locator(selector).first() : page.getByTestId(testid).first();
  await loc.scrollIntoViewIfNeeded();
  const color = await loc.evaluate((e) => getComputedStyle(e).color);
  const prev = await loc.evaluate((e) => { const all = [e, ...e.querySelectorAll('*')]; const saved = all.map((n) => n.style.color); all.forEach((n) => { n.style.setProperty('color', 'transparent', 'important'); n.style.setProperty('text-shadow', 'none', 'important'); }); return saved; });
  const png = await loc.screenshot();
  await loc.evaluate((e, saved) => { const all = [e, ...e.querySelectorAll('*')]; all.forEach((n, i) => { n.style.removeProperty('text-shadow'); n.style.removeProperty('color'); if (saved[i]) n.style.color = saved[i]; }); }, prev);
  const stats = await page.evaluate(async (b64) => {
    const img = new Image(); img.src = 'data:image/png;base64,' + b64; await img.decode();
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height; const x = c.getContext('2d'); x.drawImage(img, 0, 0);
    const d = x.getImageData(0, 0, c.width, c.height).data; const px = [];
    const inset = Math.min(5, Math.floor(Math.min(c.width, c.height) / 4));    // écarte les coins arrondis et le liseré : ils montrent ce qui est derrière l'élément, pas son fond
    for (let y = inset; y < c.height - inset; y += 2) for (let xx = inset; xx < c.width - inset; xx += 2) { const i = (y * c.width + xx) * 4; px.push([d[i], d[i + 1], d[i + 2]]); }
    return px;
  }, png.toString('base64'));
  const fg = parse(color);
  const ratios = stats.map((p) => ratio(fg, p)).sort((a, b) => a - b);
  const worst = ratios[0], p1 = ratios[Math.floor(ratios.length * 0.01)];
  out.contrast.push({ element: label, textColor: color, worst: +worst.toFixed(2), p1: +p1.toFixed(2), samples: ratios.length });
  console.log('contraste', label, 'pire', worst.toFixed(2), 'centile 1', p1.toFixed(2), worst >= 4.5 ? 'OK ≥4.5' : 'SOUS 4.5');
}

// --- boutique déconnecté
for (const w of [390, 1440]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: w >= 1440 ? 900 : 844 } });
  const page = await ctx.newPage();
  await page.goto('http://localhost:8081/'); await page.waitForSelector('[data-testid=home]'); await page.waitForTimeout(1500);
  await axeRun(page, 'boutique accueil (déconnecté)', w); await targets(page, 'boutique accueil (déconnecté)', w);
  if (w === 1440) {
    await contrast(page, 'hero-caption', 'légende de la photo d\'accueil (sur menthe/ambre)');
    await contrast(page, null, 'texte du bandeau d\'accueil (blanc sur jade)', '[data-testid=home] h1, [data-testid=home] [role=heading][aria-level="1"]');
    await contrast(page, 'photo-badge', 'badge « Photo illustrative » (accueil)', '[data-testid=hero-photo] [data-testid=photo-badge]');
    await contrast(page, null, 'titre du cadre vidéo (verre strié)', '[data-testid=home-video-zone] [role=heading]');
  }
  await ctx.close();
}
// --- boutique connecté
for (const w of [390, 1440]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: w >= 1440 ? 900 : 844 } });
  const page = await ctx.newPage();
  await login(page, 'http://localhost:8081', 'customer.a');
  await axeRun(page, 'boutique accueil (connecté)', w);
  await page.goto('http://localhost:8081/catalog'); await page.waitForSelector('[data-testid=catalog-count]'); await page.waitForTimeout(1500);
  await axeRun(page, 'boutique catalogue', w); await targets(page, 'boutique catalogue', w);
  await page.getByText('Calculateur de gestion moteur (FADEC)').first().click(); await page.waitForSelector('[data-testid=gallery]'); await page.waitForTimeout(1500);
  await axeRun(page, 'boutique fiche produit', w); await targets(page, 'boutique fiche produit', w);
  await ctx.close();
}
// --- back-office
for (const w of [390, 1440]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: w >= 1440 ? 900 : 844 } });
  const page = await ctx.newPage();
  await login(page, 'http://localhost:8082', 'admin.demo');
  await page.goto('http://localhost:8082/catalog'); await page.waitForTimeout(3000);
  await axeRun(page, 'back-office tableau Produits', w); await targets(page, 'back-office tableau Produits', w);
  await ctx.close();
}
// --- Web Vitals de laboratoire : accueil déconnecté, cache vide, 3 passes
for (const w of [390, 1440]) {
  for (let k = 1; k <= 3; k++) {
    const ctx = await browser.newContext({ viewport: { width: w, height: w >= 1440 ? 900 : 844 } });
    const page = await ctx.newPage();
    let bytes = 0; const imgs = []; let media = 0;
    page.on('response', async (r) => { try { const len = Number(r.headers()['content-length'] ?? 0); bytes += len; const t = r.headers()['content-type'] ?? ''; if (t.startsWith('image/') || /\/photos\//.test(r.url())) imgs.push(`${r.url().split('/').pop()}:${len}`); if (t.startsWith('video/')) media++; } catch { /* ignore */ } });
    await page.addInitScript(() => { window.__v = { lcp: 0, cls: 0 }; new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__v.lcp = e.startTime; }).observe({ type: 'largest-contentful-paint', buffered: true }); new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__v.cls += e.value; }).observe({ type: 'layout-shift', buffered: true }); });
    await page.goto('http://localhost:8081/'); await page.waitForSelector('[data-testid=home]'); await page.waitForLoadState('networkidle').catch(() => {}); await page.waitForTimeout(2500);
    const v = await page.evaluate(() => window.__v);
    out.vitals.push({ width: w, run: k, lcpMs: Math.round(v.lcp), cls: +v.cls.toFixed(4), transferredKB: Math.round(bytes / 1024), images: imgs, videoRequestsBeforeClick: media });
    console.log('vitals', w, 'passe', k, 'LCP', Math.round(v.lcp), 'ms · CLS', v.cls.toFixed(4), '· octets', Math.round(bytes / 1024), 'Ko · images', imgs.join(' '), '· vidéo avant clic', media);
    await ctx.close();
  }
}
await browser.close();
fs.writeFileSync(process.argv[2] ?? 'measure-design.json', JSON.stringify(out, null, 2));
