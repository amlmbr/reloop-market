/**
 * Back-office : tableau des PRODUITS (catalogue MongoDB) : colonnes, recherche par nom / référence / description, filtres (catégorie, secteur, statut) et réinitialisation,
 * tri, pagination, disponibilité lue auprès de Stock, détail dépliable (attributs, compatibilités sourcées, « Non renseigné »), création avec secteur / marque / référence
 * fabricant, modification, archivage, droits, téléphone (cartes) et clavier. Données `RL-TST-E2E-PRD-*` (purgées par le teardown global).
 */
import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { clippedElements, loginAdminOk, e2eSku } from '../support.ts';

const here = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(here, '..', '..', '..', 'docs', 'evidence', 'cloture-20261120', 'captures');
fs.mkdirSync(SHOTS, { recursive: true });

const open = async (page: Page, user = 'catalog.demo') => {
  await loginAdminOk(page, user, '/catalog');
  await expect(page.getByTestId('page-title')).toHaveText('Catalogue');
  await expect(page.getByTestId('catalog-count')).toBeVisible();
};
const sku = () => `${e2eSku('PRD')}-${Math.random().toString(16).slice(2, 8).toUpperCase()}`;

async function createProduct(page: Page, code: string, over: { name?: string; sector?: string; brand?: string; mfr?: string; family?: string } = {}) {
  await page.getByTestId('new-product').click();
  await page.getByTestId('f-sku').fill(code);
  await page.getByTestId('f-name').fill(over.name ?? 'Servomoteur de gouverne E2E');
  await page.getByTestId('f-price').fill('149,90');
  await page.getByTestId('f-cat-MOTOR').click();
  if (over.sector) await page.getByTestId(`f-sector-${over.sector}`).click();
  if (over.family) await page.getByTestId('f-family').fill(over.family);
  if (over.brand) await page.getByTestId('f-brand').fill(over.brand);
  if (over.mfr) await page.getByTestId('f-mfr').fill(over.mfr);
  await page.getByTestId('f-attr-voltage').fill('28');
  await page.getByTestId('f-attr-power_w').fill('250');
  await page.getByTestId('f-attr-rotation_speed_rpm').fill('3000');
  await page.getByTestId('f-publish').click();
  await page.getByTestId('f-save').click();
  await expect(page.getByTestId('catalog-flash')).toContainText(code);
}

test.describe('Back-office : tableau des produits (bureau)', () => {
  test.beforeEach(async ({ page }) => { await page.setViewportSize({ width: 1440, height: 900 }); });

  test('tableau : colonnes, vignette, référence, secteur, prix, disponibilité Stock avec son contexte de lecture, statut ; capture', async ({ page }) => {
    await open(page);
    const table = page.getByTestId('products-table');
    await expect(table).toBeVisible();
    for (const col of ['Référence', 'Nom', 'Catégorie', 'Secteur', 'Prix HT', 'Disponibilité', 'Statut']) await expect(table.getByRole('columnheader', { name: col })).toBeVisible();
    const first = page.locator('[data-testid^="prow-"]').first();
    await expect(first).toContainText(/\d+,\d{2}\s*€/);
    await expect(first.getByRole('img').first()).toBeVisible();                                   // vignette (illustration indicative étiquetée)
    await expect(page.getByTestId('stock-context')).toContainText('Disponibilité lue auprès du service Stock');
    await expect(first.locator('[data-testid^="stock-"]')).toBeVisible({ timeout: 15_000 });
    expect(await clippedElements(page)).toEqual([]);
    await page.screenshot({ path: path.join(SHOTS, 'produits-tableau-bureau.png') });
  });

  test('recherche par nom, référence et description ; filtres secteur, catégorie, statut ; réinitialisation ; tri par référence', async ({ page }) => {
    await open(page);
    const total = async () => Number(/(\d+) produit/.exec(await page.getByTestId('catalog-count').innerText())![1]);
    const all = await total();
    // référence : préfixe, sans casse
    await page.getByTestId('catalog-search').fill('rl-aer');
    await expect.poll(total).toBe(10);
    await expect(page.locator('[data-testid^="prow-"]').first()).toContainText('RL-AER');
    // nom
    await page.getByTestId('catalog-search').fill('cabine');
    await expect(page.locator('[data-testid^="prow-"]').filter({ hasText: 'cabine' }).first()).toBeVisible();
    // description (mot présent dans toutes les références amorcées)
    await page.getByTestId('catalog-search').fill('démonstration');
    await expect.poll(total).toBeGreaterThan(10);
    await page.getByTestId('catalog-search').fill('');
    await expect.poll(total).toBe(all);
    // secteur + catégorie
    await page.getByTestId('sector-AERONAUTICS').click();
    await expect.poll(total).toBe(10);
    await page.getByTestId('cat-SENSOR').click();
    await expect.poll(total).toBe(2);
    for (const row of await page.locator('[data-testid^="prow-"]').all()) { await expect(row).toContainText('Aéronautique civile'); await expect(row).toContainText('Capteurs'); }
    await expect(page.getByTestId('catalog-reset')).toContainText('Réinitialiser (2)');
    // statut : aucun archivé dans ce secteur filtré ; puis réinitialisation complète
    await page.getByTestId('status-INACTIVE').click();
    await expect(page.getByTestId('catalog-empty')).toBeVisible();
    await page.getByTestId('catalog-empty-reset').click();
    await expect.poll(total).toBe(all);
    await expect(page.getByTestId('catalog-reset')).toBeDisabled();
    // tri par référence : ordre croissant sur la page affichée
    await page.getByTestId('csort-SKU_ASC').click();
    await expect.poll(async () => { const t = await page.locator('[data-testid^="prow-"]').allInnerTexts(); const skus = t.map((x) => /RL-[A-Z0-9-]+/.exec(x)![0]); return JSON.stringify(skus) === JSON.stringify([...skus].sort()) && skus.length > 1; }).toBe(true);
    // pagination reliée à l'API
    await page.getByTestId('cpage-next').click();
    await expect(page.getByTestId('catalog-count')).toContainText('page 2');
    await page.getByTestId('cpage-prev').click();
    await expect(page.getByTestId('catalog-count')).toContainText('page 1');
  });

  test('création avec secteur, famille, marque et référence fabricant ; détail ; modification ; archivage ; « Non renseigné » pour les champs absents', async ({ page }) => {
    const code = sku();
    await open(page);
    await createProduct(page, code, { sector: 'AERONAUTICS', family: 'Aviation légère E2E', brand: 'Aerolis-E2E', mfr: `FAB-${code.slice(-6)}` });
    await page.getByTestId('catalog-search').fill(code);
    await page.getByTestId('csort-UPDATED_DESC').click();   // la recherche texte rapproche aussi « E2E » des produits d'essai des autres scénarios : le plus récent doit passer en tête (comme dans admin.spec.ts)
    const row = page.getByTestId(`prow-${code}`);
    await expect(row).toContainText('Aéronautique civile');
    await expect(row).toContainText('Aerolis-E2E');
    await expect(row).toContainText(`FAB-${code.slice(-6)}`);
    await expect(row).toContainText('Publié');
    await row.getByTestId(`detail-${code}`).click();
    const panel = page.getByTestId(`detail-panel-${code}`);
    await expect(panel).toContainText('Aviation légère E2E');
    await expect(panel).toContainText('Vitesse');
    await expect(panel).toContainText('3000');
    await expect(panel).toContainText('Aucune compatibilité documentée');
    await expect(panel).toContainText('Aucune photographie enregistrée');
    // modification : la saisie utile est conservée, la version augmente
    await page.getByTestId(`edit-${code}`).click();
    await expect(page.getByTestId('f-brand')).toHaveValue('Aerolis-E2E');
    await page.getByTestId('f-brand').fill('Aerolis-E2E-bis');
    await page.getByTestId('f-save').click();
    await expect(page.getByTestId('catalog-flash')).toContainText('version 2');
    await expect(page.getByTestId(`prow-${code}`)).toContainText('Aerolis-E2E-bis');
    // archivage : statut visible, historique conservé ; le filtre « Archivés » le retrouve
    await page.getByTestId(`archive-${code}`).click();
    await expect(page.getByTestId('catalog-flash')).toContainText('archivé');
    await expect(page.getByTestId(`prow-${code}`)).toContainText('Archivé');
    await page.getByTestId('status-INACTIVE').click();
    await expect(page.getByTestId(`prow-${code}`)).toBeVisible();
    // restauration : « Restaurer » remet le produit en service (plus archivé, de nouveau archivable) ; le bouton « Archiver » est absent tant qu'il est archivé
    await expect(page.getByTestId(`archive-${code}`)).toHaveCount(0);
    await page.getByTestId(`restore-${code}`).click();
    await expect(page.getByTestId('catalog-flash')).toContainText('restauré');
    await page.getByTestId('status-ACTIVE').click();
    await expect(page.getByTestId(`prow-${code}`)).toBeVisible();
    await expect(page.getByTestId(`prow-${code}`)).not.toContainText('Archivé');
    await expect(page.getByTestId(`restore-${code}`)).toHaveCount(0);
    await expect(page.getByTestId(`archive-${code}`)).toBeVisible();
  });

  test('erreurs de saisie : messages précis et saisie conservée ; clavier : le formulaire s\'ouvre et se valide sans souris', async ({ page }) => {
    await open(page);
    await page.getByTestId('new-product').focus();
    await page.keyboard.press('Enter');
    await expect(page.getByTestId('product-form')).toBeVisible();
    await page.getByTestId('f-sku').fill('x');
    await page.getByTestId('f-name').fill('Saisie conservée');
    await page.getByTestId('f-brand').fill('m'.repeat(81));
    await page.getByTestId('f-save').focus();
    await page.keyboard.press('Enter');
    const problems = page.getByTestId('form-problems');
    await expect(problems).toContainText('Référence (SKU)');
    await expect(problems).toContainText('Prix');
    await expect(problems).toContainText('Marque : 80 caractères');
    await expect(page.getByTestId('f-name')).toHaveValue('Saisie conservée');
  });

  test('droits : un analyste lit le tableau et le détail, sans bouton de création, de modification ni d\'archivage', async ({ page }) => {
    await open(page, 'analyst.demo');
    await expect(page.getByTestId('new-product')).toHaveCount(0);
    await expect(page.locator('[data-testid^="edit-"]')).toHaveCount(0);
    await expect(page.locator('[data-testid^="archive-"]')).toHaveCount(0);
    const first = page.locator('[data-testid^="prow-"]').first();
    await first.locator('[data-testid^="detail-"]').click();
    await expect(page.locator('[data-testid^="detail-panel-"]').first()).toContainText('Référence fabricant');
  });

  test('service Stock indisponible : le tableau reste utilisable, la disponibilité est signalée', async ({ page }) => {
    await page.route(/\/v1\/availability/, (r) => r.fulfill({ status: 503, headers: { 'access-control-allow-origin': 'http://localhost:8082' }, contentType: 'application/problem+json', body: JSON.stringify({ status: 503, code: 'UPSTREAM_UNAVAILABLE', title: 'Service Unavailable' }) }));
    await open(page);
    await expect(page.getByTestId('stock-context')).toContainText('injoignable');
    await expect(page.locator('[data-testid^="prow-"]').first()).toContainText('Stock indisponible');
  });
});

test.describe('Back-office : tableau des produits (téléphone)', () => {
  test('cartes à la place du tableau : aucune troncature, actions identifiables et au pas tactile ; capture', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page);
    await expect(page.getByTestId('products-table')).toHaveCount(0);
    const card = page.locator('[data-testid^="prow-"]').first();
    await expect(card).toBeVisible();
    await expect(card).toContainText(/\d+,\d{2}\s*€/);
    const detail = card.locator('[data-testid^="detail-"]');
    expect((await detail.boundingBox())!.height).toBeGreaterThanOrEqual(40);
    await detail.click();
    await expect(page.locator('[data-testid^="detail-panel-"]').first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await clippedElements(page)).toEqual([]);
    await page.screenshot({ path: path.join(SHOTS, 'produits-cartes-mobile.png') });
  });
});
