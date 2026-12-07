// Captures du formulaire « Nouvelle demande » (3 étapes) à 1440 px et 390 px sur la pile RÉELLE. Script d'observation (pas un test) ; usage :
//   node --env-file=../../.env shots-repairs.mjs [dossier-de-sortie]
// Prérequis : applications exportées servies sur 8081 (npx serve -s ../../Frontend/apps/customer/dist -l 8081), pile `core` démarrée.
import { chromium } from '@playwright/test';
import fs from 'node:fs';

const OUT = process.argv[2] ?? 'test-results/repairs-redesign';
fs.mkdirSync(OUT, { recursive: true });
const pw = process.env.SEED_USER_PASSWORD;
const browser = await chromium.launch();

for (const [w, h, tag] of [[1440, 900, 'desktop'], [390, 844, 'mobile']]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  await page.goto('http://localhost:8081/');
  await page.getByTestId('home-signin').click();
  await page.locator('#username').fill('customer.a');
  await page.locator('#password').fill(pw);
  await page.locator('#kc-login').click();
  await page.getByTestId('home-catalog').waitFor();
  await page.goto('http://localhost:8081/repairs');
  await page.getByTestId('repair-form').waitFor();
  await page.getByTestId('rf-model-0').waitFor();
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${OUT}/${tag}-1-equipement.png` });
  await page.getByTestId('rf-model-0').click();
  await page.getByTestId('rf-next').click();
  await page.getByTestId('rf-category-PUMP').waitFor();
  await page.waitForTimeout(500);
  await page.getByTestId('rf-category-PUMP').click();
  await page.getByTestId('rf-extra-add').click();
  await page.getByTestId('rf-extra-SENSOR').click();
  await page.getByTestId('rf-extra-ELECTRONIC_BOARD').click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${OUT}/${tag}-2-pieces.png` });
  await page.getByTestId('rf-extra-add').click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${OUT}/${tag}-2b-pieces-picker-closed.png` });
  await page.getByTestId('rf-next').click();
  await page.getByTestId('rf-symptom').waitFor();
  await page.getByTestId('rf-symptom').fill('La pompe fuit au niveau du joint et la pression chute.');
  await page.getByTestId('rf-budget').fill('500');
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${OUT}/${tag}-3-details.png` });
  if (tag === 'mobile') {
    await page.getByTestId('rf-summary-toggle').click();
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${OUT}/${tag}-4-recap-ouvert.png` });
  }
  await ctx.close();
}
await browser.close();
console.log('OK', OUT);
