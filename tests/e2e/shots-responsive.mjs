// Captures du rendu RÉEL aux cinq largeurs de test (360, 390, 768, 1024, 1440). Script d'observation (pas un test) ; usage :
//   node --env-file=../../.env shots-responsive.mjs [dossier-de-sortie]
import { chromium } from '@playwright/test';
import fs from 'node:fs';

const OUT = process.argv[2] ?? 'test-results/responsive';
fs.mkdirSync(OUT, { recursive: true });
const pw = process.env.SEED_USER_PASSWORD;
const SIZES = [[360, 740], [390, 844], [768, 1024], [1024, 768], [1440, 900]];
const browser = await chromium.launch();

async function keycloak(page, user) {
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(pw);
  await page.locator('#kc-login').click();
}

for (const [w, h] of SIZES) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } });
  const shop = await ctx.newPage();
  await shop.goto('http://localhost:8081/');
  await shop.getByTestId('home').waitFor();
  await shop.waitForTimeout(800);
  await shop.screenshot({ path: `${OUT}/shop-${w}-home-anon.png` });
  await shop.getByTestId('home-signin').click();
  await keycloak(shop, 'customer.a');
  await shop.getByTestId('home-catalog').waitFor();
  await shop.waitForTimeout(1200);
  await shop.screenshot({ path: `${OUT}/shop-${w}-home.png` });
  await shop.goto('http://localhost:8081/catalog');
  await shop.getByTestId('catalog-count').waitFor();
  await shop.waitForTimeout(1000);
  await shop.screenshot({ path: `${OUT}/shop-${w}-catalog.png` });
  const first = shop.locator('[data-testid^="product-"]:not([data-testid^="product-price"])').first();
  await first.click();
  await shop.getByTestId('product-name').waitFor();
  await shop.waitForTimeout(1000);
  await shop.screenshot({ path: `${OUT}/shop-${w}-product.png` });
  if (w < 768) {
    await shop.getByTestId('burger').click().catch(() => {});
    await shop.waitForTimeout(500);
    await shop.screenshot({ path: `${OUT}/shop-${w}-drawer.png` });
  }
  await ctx.close();

  const ctx2 = await browser.newContext({ viewport: { width: w, height: h } });
  const admin = await ctx2.newPage();
  await admin.goto('http://localhost:8082/');
  await admin.getByTestId('signin-button').click();
  await keycloak(admin, 'admin.demo');
  await admin.getByTestId('kpi-orders-value').waitFor();
  await admin.waitForTimeout(2000);
  await admin.screenshot({ path: `${OUT}/admin-${w}-overview.png` });
  await admin.goto('http://localhost:8082/orders');
  await admin.waitForTimeout(1500);
  await admin.screenshot({ path: `${OUT}/admin-${w}-orders.png` });
  await ctx2.close();
}
await browser.close();
console.log('captures prêtes :', OUT);
