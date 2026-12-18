/** Back-office : français / anglais conservé, menus adaptés au rôle, livreur centré sur ses missions. Captures dans docs/evidence/experience-20261217/. */
import { expect, test } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { loginAdminOk } from './../support.ts';

const SHOTS = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'docs', 'evidence', 'experience-20261217', 'captures');
fs.mkdirSync(SHOTS, { recursive: true });

test('back-office en anglais, conservé après actualisation', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAdminOk(page, 'catalog.demo', '/catalog');
  await page.getByTestId('topbar-language').getByTestId('lang-en').click();
  await expect(page.getByTestId('new-product')).toContainText('New product');
  await expect(page.getByTestId('nav-catalog')).toContainText('Catalogue');
  await page.screenshot({ path: path.join(SHOTS, 'admin-catalogue-bureau-en.png') });
  await page.reload();
  await expect(page.getByTestId('new-product')).toContainText('New product', { timeout: 30_000 });
  await page.getByTestId('topbar-language').getByTestId('lang-fr').click();
  await expect(page.getByTestId('new-product')).not.toContainText('New product');
});

test('menus selon le rôle : le gestionnaire du catalogue ne voit ni commandes ni réceptions ; le livreur ne voit que ses missions', async ({ page, browser }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAdminOk(page, 'catalog.demo', '/catalog');
  await expect(page.getByTestId('nav-catalog')).toBeVisible();
  for (const hidden of ['nav-orders', 'nav-receipts', 'nav-deliveries', 'nav-alerts']) await expect(page.getByTestId(hidden)).toHaveCount(0);
  for (const route of ['/orders', '/receipts', '/deliveries']) {                  // accès direct : la page s'ouvre mais le serveur refuse, aucune donnée
    await page.goto(route);
    await page.waitForTimeout(2500);
    await expect(page.locator('[data-testid^="row-"], [data-testid^="delivery-row-"]')).toHaveCount(0);
    await page.screenshot({ path: path.join(SHOTS, `acces-direct-${route.slice(1)}-catalogue.png`) });
  }
  const courier = await (await browser.newContext({ baseURL: 'http://localhost:8082', viewport: { width: 390, height: 844 } })).newPage();
  await loginAdminOk(courier, 'courier.a', '/courier');
  await expect(courier.getByTestId('nav-courier')).toBeVisible();
  for (const hidden of ['nav-catalog', 'nav-orders', 'nav-settings']) await expect(courier.getByTestId(hidden)).toHaveCount(0);
  await courier.screenshot({ path: path.join(SHOTS, 'livreur-telephone-fr.png') });
});

test('chiffre d\'affaires mensuel : l\'analyste le lit avec sa couverture et peut l\'exporter ; la logistique ne le voit pas', async ({ page, browser }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAdminOk(page, 'analyst.demo', '/reports');
  await page.getByTestId('report-tab-monthly').click();
  await expect(page.getByTestId('monthly-summary')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId('monthly-coverage')).toBeVisible();
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByTestId('monthly-download').click()]);
  expect(download.suggestedFilename()).toMatch(/^chiffre-affaires-\d{4}-\d{2}\.csv$/);
  await page.screenshot({ path: 'test-results/mensuel.png' });
  const other = await (await browser.newContext({ baseURL: 'http://localhost:8082' })).newPage();
  await loginAdminOk(other, 'logistics.demo', '/reports');
  await expect(other.getByTestId('report-tab-monthly')).toHaveCount(0);
});
