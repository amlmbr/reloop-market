// Captures des interfaces pour le README (boutique et back-office, vraies données de démonstration) :
//   node --env-file=../../.env shots-readme.mjs [dossier-de-sortie]       (pile démarrée : scripts/up.py --all)
// Une capture JPEG par écran, rôle par rôle ; aucun mot de passe n'est écrit nulle part (lu dans l'environnement).
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const OUT = path.resolve(process.argv[2] ?? '../../docs/assets/interfaces');
fs.mkdirSync(OUT, { recursive: true });
const pw = process.env.SEED_USER_PASSWORD;
if (!pw) throw new Error('SEED_USER_PASSWORD absent : lancer avec node --env-file=../../.env');
const browser = await chromium.launch();
const CUSTOMER = 'http://localhost:8081', ADMIN = 'http://localhost:8082';

const ONLY = process.env.ONLY ? process.env.ONLY.split(',') : null;      // ex. ONLY=boutique-07-suivi-livreur-en-direct,backoffice-04-logistique-livraisons-en-direct
const LIVE = process.env.LIVE_ORDER ?? '815';                             // commande en cours de livraison (scripts/demo_donnees.py livraison)
async function shot(page, name, { full = false, wait = 1500 } = {}) {
  if (ONLY && !ONLY.includes(name)) return;
  await page.waitForTimeout(wait);
  await page.screenshot({ path: path.join(OUT, `${name}.jpg`), type: 'jpeg', quality: 82, fullPage: full });
  console.log('capture', name);
}
async function keycloak(page, user) {
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(pw);
  await page.locator('#kc-login').click();
}
async function customer(width = 1440, height = 900) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: 'light', reducedMotion: 'reduce' });
  const page = await ctx.newPage();
  await page.goto(CUSTOMER + '/');
  await page.getByTestId('home').waitFor();
  return { ctx, page };
}
async function admin(user, route = '/', width = 1440, height = 900) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: 'light', reducedMotion: 'reduce' });
  const page = await ctx.newPage();
  await page.goto(ADMIN + route);
  await page.getByTestId('signin-button').click();
  await keycloak(page, user);
  await page.getByTestId(width < 700 ? 'courier-mission-list' : 'app-shell').first().waitFor({ timeout: 60000 }).catch(() => undefined);
  return { ctx, page };
}

// ---------------------------------------------------------------- boutique (client)
{
  const { ctx, page } = await customer();
  await shot(page, 'boutique-01-accueil');
  await page.goto(CUSTOMER + '/catalog');
  await shot(page, 'boutique-02-catalogue-public');
  await page.goto(CUSTOMER + '/');
  await page.getByTestId('home-signin').click();
  await keycloak(page, 'customer.a');
  await page.getByTestId('dashboard').waitFor({ timeout: 60000 });
  await page.goto(CUSTOMER + '/catalog');
  await page.getByTestId('catalog-count').waitFor();
  await page.getByTestId('sector-AERONAUTICS').click().catch(() => undefined);
  await shot(page, 'boutique-03-catalogue-aeronautique');
  await page.getByTestId(/^product-\d+$/).first().click();
  await page.getByTestId('product-name').waitFor();
  await page.getByTestId('repairers-block').scrollIntoViewIfNeeded();
  await shot(page, 'boutique-04-fiche-produit-et-reparation');
  await page.goto(CUSTOMER + '/dashboard');
  await shot(page, 'boutique-05-mon-espace', { wait: 3000 });
  await page.goto(CUSTOMER + '/orders');
  await shot(page, 'boutique-06-mes-commandes', { wait: 2500 });
  await page.goto(`${CUSTOMER}/order/${LIVE}`);
  await page.getByTestId('live-tracking').waitFor({ timeout: 30000 }).catch(() => undefined);
  await page.getByTestId('live-tracking').scrollIntoViewIfNeeded().catch(() => undefined);
  await shot(page, 'boutique-07-suivi-livreur-en-direct', { wait: 3000 });
  await page.goto(CUSTOMER + '/repairs');
  await page.getByTestId('rf-sector').waitFor();
  await page.getByTestId('rf-sector-AUTOMOTIVE').click();
  await shot(page, 'boutique-08-demande-reparation-par-secteur', { wait: 1500 });
  await page.goto(CUSTOMER + '/repairs');
  const row = page.locator('[data-testid^="repair-row-"]').first();
  if (await row.isVisible().catch(() => false)) { await row.click(); await page.getByTestId('repair-title').waitFor(); await page.getByTestId('repair-assignment').scrollIntoViewIfNeeded().catch(() => undefined); await shot(page, 'boutique-09-suivi-reparation-reparateur'); }
  await page.goto(CUSTOMER + '/dashboard');
  await page.getByTestId('assistant-launcher').click();
  await page.getByTestId('assistant-panel').waitFor();
  await shot(page, 'boutique-10-assistant');
  await ctx.close();
}
// ---------------------------------------------------------------- boutique sur téléphone
{
  const { ctx, page } = await customer(390, 844);
  await page.getByTestId('home-signin').click();
  await keycloak(page, 'customer.a');
  await page.getByTestId('dashboard').waitFor({ timeout: 60000 });
  await page.goto(`${CUSTOMER}/order/${LIVE}`);
  await page.getByTestId('live-tracking').waitFor({ timeout: 30000 }).catch(() => undefined);
  await page.getByTestId('live-tracking').scrollIntoViewIfNeeded().catch(() => undefined);
  await shot(page, 'boutique-11-telephone-suivi-livreur', { wait: 3000 });
  await ctx.close();
}
// ---------------------------------------------------------------- back-office par rôle
const BO = [
  ['admin.demo', [['/', 'backoffice-01-admin-vue-d-ensemble', 3500], ['/orders', 'backoffice-02-admin-commandes', 1500], ['/catalog', 'backoffice-03-admin-catalogue', 2000], ['/reports', 'backoffice-07-admin-rapports', 2500],
                  ['/alerts', 'backoffice-08-admin-alertes', 2000], ['/observability', 'backoffice-09-admin-observabilite', 3000], ['/assistant', 'backoffice-10-admin-assistant', 2000]]],
  ['logistics.demo', [['/deliveries', 'backoffice-04-logistique-livraisons-en-direct', 4000], ['/logistics', 'backoffice-05-logistique-stock', 2000]]],
  ['sales.demo', [['/repairs', 'backoffice-06-commercial-reparations', 2500], ['/repairers', 'backoffice-06b-commercial-reparateurs', 2500]]],
  ['analyst.demo', [['/reports', 'backoffice-11-analyste-rapports', 2500]]],
];
for (const [user, pages] of BO) {
  const { ctx, page } = await admin(user, pages[0][0]);
  for (const [route, name, wait] of pages) {
    await page.goto(ADMIN + route);
    await page.getByTestId('app-shell').waitFor({ timeout: 30000 }).catch(() => undefined);
    if (route === '/repairs') { const r = page.locator('[data-testid^="rrow-"]').first(); if (await r.isVisible().catch(() => false)) await r.click(); }
    await shot(page, name, { wait });
  }
  await ctx.close();
}
{
  const { ctx, page } = await admin('courier.a', '/courier', 390, 844);
  await shot(page, 'backoffice-12-livreur-telephone', { wait: 3000 });
  await ctx.close();
}
await browser.close();
