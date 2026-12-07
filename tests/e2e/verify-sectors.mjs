// Vérification visuelle du catalogue multi-secteurs (automobile + aéronautique) : connexion réelle, recherche, capture.
// Navigation par clics (pas de page.goto après connexion : le jeton est en mémoire seulement, un rechargement complet le perdrait).
// Script d'observation (pas un test) : node --env-file=../../.env verify-sectors.mjs
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const OUT = path.resolve('../../docs/evidence/sectors');
fs.mkdirSync(OUT, { recursive: true });
const pw = process.env.SEED_USER_PASSWORD;
const browser = await chromium.launch();
const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 }, colorScheme: 'light' })).newPage();
await page.goto('http://localhost:8081/');
await page.getByTestId('home-signin').click();
await page.locator('#username').fill('customer.a');
await page.locator('#password').fill(pw);
await page.locator('#kc-login').click();
await page.getByTestId('home-catalog').waitFor({ timeout: 20000 });
await page.getByTestId('home-catalog').click();
await page.getByTestId('catalog-search').waitFor({ timeout: 20000 });

for (const q of ['automobile', 'aéronautique', 'calculateur', 'avionique']) {
  await page.getByTestId('catalog-search').fill('');
  await page.getByTestId('catalog-search').fill(q);
  await page.waitForTimeout(1200);
  const count = await page.locator('[data-testid^="product-"]:not([data-testid*="price"]):not([data-testid*="image"])').count().catch(() => 0);
  const texts = (await page.locator('[data-testid^="product-"]:not([data-testid*="price"]):not([data-testid*="image"])').allInnerTexts().catch(() => [])).join(' | ').replace(/\s+/g, ' ').slice(0, 260);
  console.log(q, '-> cartes:', count, '|', texts);
  await page.screenshot({ path: path.join(OUT, `catalog-${q}.png`) });
}
await browser.close();
