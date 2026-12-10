/**
 * Rapport hebdomadaire du chiffre d'affaires (ADR-035) dans un vrai navigateur et la vraie pile : historique des révisions, consultation (chiffres, comparaison, jours, qualité,
 * conventions), téléchargement des exports, droits (l'analyse lit mais ne relance pas et ne voit pas les adresses), relance autorisée suivie jusqu'à son résultat, téléphone.
 * Les montants affichés sont comparés à ceux de l'API analytique : l'écran ne calcule rien.
 */
import { test, expect, type Page } from '@playwright/test';
import { helper, loginAdminOk } from '../support.ts';

const eur = (cents: number) => `${cents < 0 ? '-' : ''}${String(Math.floor(Math.abs(cents) / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')},${String(Math.abs(cents) % 100).padStart(2, '0')} €`;

async function openWeekly(page: Page, user: string) {
  await loginAdminOk(page, user, '/reports');
  await expect(page.getByTestId('page-title')).toHaveText('Rapports');
  await page.getByTestId('report-tab-weekly').click();
  await expect(page.getByTestId('weekly-panel')).toBeVisible();
}

test('l\'administration consulte un rapport hebdomadaire : chiffres, comparaison, qualité, conventions, notifications et exports', async ({ page }) => {
  await openWeekly(page, 'admin.demo');
  await expect(page.getByTestId('weekly-history')).toBeVisible();
  const rows = page.locator('[data-testid^="weekly-row-"]');
  await expect(rows.first()).toBeVisible({ timeout: 30000 });
  await rows.first().click();
  await expect(page.getByTestId('weekly-detail')).toBeVisible();
  await expect(page.getByTestId('weekly-title')).toContainText('Semaine 20');
  await expect(page.getByTestId('weekly-revision')).toContainText('Révision');
  await expect(page.getByTestId('weekly-test-money')).toContainText('aucun encaissement réel');
  await expect(page.getByTestId('weekly-identity')).toContainText('Europe/Paris');
  await expect(page.getByTestId('weekly-identity')).toContainText('curated v');
  for (const f of ['gross', 'refunds', 'net', 'sales', 'paid', 'basket', 'declined']) await expect(page.getByTestId(`weekly-fig-${f}`)).toBeVisible();
  await expect(page.getByTestId('weekly-fig-net-value')).toHaveText(/€$|n\/a$/);
  await expect(page.getByTestId('weekly-days')).toBeVisible();
  await expect(page.locator('[data-testid^="weekly-bar-"]')).toHaveCount(7);
  await expect(page.getByTestId('weekly-quality')).toContainText('Doublons écartés');
  await expect(page.getByTestId('weekly-pilotage')).toContainText('livraisons');
  await expect(page.getByTestId('weekly-notifications')).toBeVisible();                 // administration seulement
  for (const f of ['pdf', 'xlsx', 'csv']) await expect(page.getByTestId(`weekly-download-${f}`)).toBeVisible();
});

test('l\'écran affiche exactement les montants stockés (il ne calcule rien)', async ({ page }) => {
  const stored = helper('weekly-report-latest') as { id: number; week_label: string; revision: number; gross: number; net: number; refunds: number };
  await openWeekly(page, 'admin.demo');
  await page.getByTestId(`weekly-row-${stored.id}`).click();
  await expect(page.getByTestId('weekly-title')).toContainText(stored.week_label);
  // l'espace des milliers est une espace ordinaire dans l'écran comme dans les exports
  expect((await page.getByTestId('weekly-fig-gross-value').innerText()).replace(/\u00a0|\u202f/g, ' ')).toBe(eur(stored.gross));
  expect((await page.getByTestId('weekly-fig-net-value').innerText()).replace(/\u00a0|\u202f/g, ' ')).toBe(eur(stored.net));
  expect((await page.getByTestId('weekly-fig-refunds-value').innerText()).replace(/\u00a0|\u202f/g, ' ')).toBe(eur(stored.refunds));
  await expect(page.getByTestId('weekly-revision')).toHaveText(`Révision ${stored.revision}`);
});

test('l\'analyse lit et télécharge mais ne relance pas et ne voit ni adresses ni états d\'envoi', async ({ page }) => {
  await openWeekly(page, 'analyst.demo');
  await expect(page.getByTestId('weekly-run')).toHaveCount(0);
  await page.locator('[data-testid^="weekly-row-"]').first().click();
  await expect(page.getByTestId('weekly-detail')).toBeVisible();
  await expect(page.getByTestId('weekly-notifications')).toHaveCount(0);
  await expect(page.getByTestId('weekly-download-pdf')).toBeVisible();
});

test('les autres rôles n\'ont pas l\'onglet du chiffre d\'affaires', async ({ page }) => {
  await loginAdminOk(page, 'logistics.demo', '/reports');
  await expect(page.getByTestId('report-tab-weekly')).toHaveCount(0);
});

test('une relance autorisée est enregistrée, suivie, puis résolue sans doublon ni révision inutile', async ({ page }) => {
  test.setTimeout(420000);
  await openWeekly(page, 'admin.demo');
  const first = page.locator('[data-testid^="weekly-week-"]').first();
  await expect(first).toBeVisible();
  const before = await page.locator('[data-testid^="weekly-row-"]').count();
  await first.click();
  await page.getByTestId('weekly-run-button').click();
  await expect(page.getByTestId('weekly-run-info')).toBeVisible();
  const request = page.locator('[data-testid^="weekly-request-"]').first();
  await expect(request).toBeVisible();
  await expect(request).toContainText(/En attente|En cours|Terminée/);
  await expect(request).toContainText('Terminée', { timeout: 360000 });                    // calcul Spark réel : environ 2 à 3 minutes
  await expect(request).toContainText(/Rapport créé|Mêmes chiffres|Révision créée/);
  expect(await page.locator('[data-testid^="weekly-row-"]').count()).toBeGreaterThanOrEqual(before);
});

test('téléphone : le rapport hebdomadaire reste lisible sans débordement horizontal', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, baseURL: 'http://localhost:8082' });
  const p = await ctx.newPage();
  await openWeekly(p, 'admin.demo');
  await p.locator('[data-testid^="weekly-row-"]').first().click();
  await expect(p.getByTestId('weekly-detail')).toBeVisible();
  expect(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await ctx.close();
});
