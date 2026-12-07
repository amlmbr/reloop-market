// Captures de la coque jade (client et back-office) à 1440 px et 390 px : barre latérale, réduite avec infobulle, menu du compte, menu mobile. Script d'observation (pas un test) ; usage :
//   node --env-file=../../.env shots-shell.mjs [dossier-de-sortie]
import { chromium } from '@playwright/test';
import fs from 'node:fs';

const OUT = process.argv[2] ?? 'test-results/shell';
fs.mkdirSync(OUT, { recursive: true });
const pw = process.env.SEED_USER_PASSWORD;
const browser = await chromium.launch();

async function kc(page, user) {
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(pw);
  await page.locator('#kc-login').click();
}

for (const [w, h, tag] of [[1440, 900, 'desktop'], [390, 844, 'mobile']]) {
  // client
  let ctx = await browser.newContext({ viewport: { width: w, height: h } });
  let page = await ctx.newPage();
  await page.goto('http://localhost:8081/');
  await page.getByTestId('home-signin').click();
  await kc(page, 'customer.a');
  await page.getByTestId('home-catalog').waitFor();
  await page.goto('http://localhost:8081/repairs');
  await page.getByTestId('repair-form').waitFor();
  await page.waitForTimeout(900);
  await page.screenshot({ path: `${OUT}/client-${tag}-repairs.png` });
  if (tag === 'desktop') {
    await page.getByTestId('sidebar-toggle').click();
    await page.waitForTimeout(500);
    await page.getByTestId('tab-catalog').hover();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${OUT}/client-desktop-rail-tooltip.png` });
    await page.getByTestId('account-menu').click();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${OUT}/client-desktop-account-menu.png` });
  } else {
    await page.getByTestId('burger').click();
    await page.waitForTimeout(600);
    await page.screenshot({ path: `${OUT}/client-mobile-menu.png` });
  }
  await ctx.close();

  // back-office
  ctx = await browser.newContext({ viewport: { width: w, height: h } });
  page = await ctx.newPage();
  await page.goto('http://localhost:8082/');
  await page.getByTestId('signin-button').click();
  await kc(page, 'admin.demo');
  await page.getByTestId('app-shell').waitFor();
  await page.waitForTimeout(2500);
  await page.screenshot({ path: `${OUT}/admin-${tag}-overview.png` });
  if (tag === 'desktop') {
    await page.getByTestId('sidebar-toggle').click();
    await page.waitForTimeout(500);
    await page.getByTestId('nav-orders').hover();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${OUT}/admin-desktop-rail-tooltip.png` });
  } else {
    await page.getByTestId('burger').click();
    await page.waitForTimeout(600);
    await page.screenshot({ path: `${OUT}/admin-mobile-menu.png` });
  }
  await ctx.close();
}
await browser.close();
console.log('OK', OUT);
