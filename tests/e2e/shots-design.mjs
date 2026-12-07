// Captures de référence de la refonte visuelle (même pages, mêmes données, mêmes largeurs avant et après) :
//   node --env-file=../../.env shots-design.mjs <dossier-de-sortie> [largeurs séparées par des virgules, défaut 1440,390]
// Écrans : accueil (déconnecté et connecté), catalogue, fiche produit, demandes de réparation (boutique) ; vue d'ensemble et tableau Produits (back-office).
// Chaque capture est accompagnée de ses dimensions et de l'horodatage dans `captures.json` ; la hauteur de la fenêtre est fixée par largeur.
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const OUT = path.resolve(process.argv[2] ?? '../../docs/evidence/design-20261123/avant');
const WIDTHS = (process.argv[3] ?? '1440,390').split(',').map(Number);
const HEIGHT = (w) => (w >= 1440 ? 900 : w >= 768 ? 1024 : 844);
fs.mkdirSync(OUT, { recursive: true });
const pw = process.env.SEED_USER_PASSWORD;
if (!pw) throw new Error('SEED_USER_PASSWORD absent : lancer avec node --env-file=../../.env');
const browser = await chromium.launch();
const index = [];

async function shot(page, name, w, fullPage = false) {
  await page.waitForTimeout(1200);
  const file = `${name}-${w}.png`;
  await page.screenshot({ path: path.join(OUT, file), fullPage });
  const dims = await page.evaluate(() => ({ viewport: `${innerWidth}x${innerHeight}`, scrollWidth: document.documentElement.scrollWidth, scrollHeight: document.documentElement.scrollHeight }));
  index.push({ file, ...dims, at: new Date().toISOString() });
  console.log('capture', file, JSON.stringify(dims));
}

for (const w of WIDTHS) {
  const ctx = await browser.newContext({ viewport: { width: w, height: HEIGHT(w) }, colorScheme: 'light', reducedMotion: 'reduce' });
  const page = await ctx.newPage();

  // --- boutique : accueil déconnecté
  await page.goto('http://localhost:8081/');
  await page.getByTestId('home').waitFor();
  await shot(page, 'boutique-accueil-deconnecte', w, true);
  // connexion Keycloak
  await page.getByTestId('home-signin').click();
  await page.locator('#username').fill('customer.a');
  await page.locator('#password').fill(pw);
  await page.locator('#kc-login').click();
  await page.getByTestId('home-catalog').waitFor();
  await page.waitForTimeout(1500);
  await shot(page, 'boutique-accueil-connecte', w, true);
  // catalogue (secteur aéronautique pour un jeu de données stable)
  await page.goto('http://localhost:8081/catalog');
  await page.getByTestId('catalog-count').waitFor();
  await shot(page, 'boutique-catalogue', w, true);
  // fiche produit stable : carte électronique aéronautique
  await page.getByTestId('catalog-search').fill('RL-AERBRD-0001');
  await page.waitForFunction(() => /1 référence/.test(document.querySelector('[data-testid="catalog-count"]')?.textContent ?? ''));
  await page.locator('[data-testid^="product-"]').first().click();
  await page.getByTestId('product-name').waitFor();
  await shot(page, 'boutique-fiche-produit', w, true);
  // réparations
  await page.goto('http://localhost:8081/repairs');
  await page.waitForTimeout(1500);
  await shot(page, 'boutique-reparations', w, true);
  await ctx.close();

  // --- back-office
  const ctxA = await browser.newContext({ viewport: { width: w, height: HEIGHT(w) }, colorScheme: 'light', reducedMotion: 'reduce' });
  const pa = await ctxA.newPage();
  await pa.goto('http://localhost:8082/');
  await pa.getByTestId('signin-button').click();
  await pa.locator('#username').fill('admin.demo');
  await pa.locator('#password').fill(pw);
  await pa.locator('#kc-login').click();
  await pa.getByTestId('app-shell').waitFor();
  await pa.getByTestId('kpi-orders').waitFor({ timeout: 30000 });
  await pa.waitForTimeout(2500);
  await shot(pa, 'backoffice-vue-ensemble', w, false);
  await pa.goto('http://localhost:8082/catalog');
  await pa.getByTestId('catalog-count').waitFor();
  await shot(pa, 'backoffice-tableau-produits', w, false);
  await ctxA.close();
}
fs.writeFileSync(path.join(OUT, 'captures.json'), JSON.stringify({ outils: 'Playwright Chromium', pile: 'compose core+data+observability, applications exportées (dist)', captures: index }, null, 2));
await browser.close();
