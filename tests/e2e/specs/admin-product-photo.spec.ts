/**
 * Back-office : photographie d'un NOUVEAU produit (ADR-038). Le gestionnaire du catalogue choisit une image ou laisse vide.
 * Vrai navigateur, vraie passerelle, vrai MinIO (compartiment `product-images`). Données `RL-TST-*-E2E-PHO-*` (produits purgés par le teardown global ;
 * chaque scénario retire lui-même la photo qu'il a envoyée : le teardown ne vide pas MinIO).
 */
import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { helper, login, loginAdminOk, e2eSku } from './../support.ts';

const here = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(here, '..', '..', '..');
const SHOTS = path.join(ROOT, 'docs', 'evidence', 'cloture-20261120', 'captures');
fs.mkdirSync(SHOTS, { recursive: true });
const PHOTO = path.join(ROOT, 'Frontend', 'apps', 'customer', 'public', 'photos', 'RL-PH-01-1600.jpg');       // vraie photographie du dépôt (provenance : docs/assets)
const sku = () => `${e2eSku('PHO')}-${Math.random().toString(16).slice(2, 8).toUpperCase()}`;

const open = async (page: Page) => {
  await loginAdminOk(page, 'catalog.demo', '/catalog');
  await expect(page.getByTestId('catalog-count')).toBeVisible();
};

async function fillProduct(page: Page, code: string) {
  await page.getByTestId('new-product').click();
  await page.getByTestId('f-sku').fill(code);
  await page.getByTestId('f-name').fill('Servomoteur avec photographie E2E');
  await page.getByTestId('f-price').fill('149,90');
  await page.getByTestId('f-cat-MOTOR').click();
  await page.getByTestId('f-attr-voltage').fill('28');
  await page.getByTestId('f-attr-power_w').fill('250');
  await page.getByTestId('f-attr-rotation_speed_rpm').fill('3000');
  await page.getByTestId('f-publish').click();
}

async function choose(page: Page, file: string | { name: string; mimeType: string; buffer: Buffer }, button = 'f-photo-choose') {
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.getByTestId(button).click()]);
  await chooser.setFiles(file);
}

async function showRow(page: Page, code: string) {
  await page.getByTestId('catalog-search').fill(code);
  await page.getByTestId('csort-UPDATED_DESC').click();
  await expect(page.getByTestId(`prow-${code}`)).toBeVisible();
}

const loaded = (page: Page, selector: string) => page.locator(selector).first().evaluate((el) => (el as HTMLImageElement).complete && (el as HTMLImageElement).naturalWidth > 0);

test.describe('Back-office : photographie à la création d\'un produit', () => {
  test.beforeEach(async ({ page }) => { await page.setViewportSize({ width: 1440, height: 900 }); });
  test.afterAll(() => { helper('library-delete', 'Servomoteur de gouverne, vue de face', 'recherche'); });   // le retrait d'une photo la laisse dans la bibliothèque partagée

  test('avec une image : aperçu, provenance obligatoire, envoi, affichage dans le tableau, le détail ET la boutique, retrait ; capture', async ({ page, browser }) => {
    const code = sku();
    await open(page);
    await fillProduct(page, code);
    await expect(page.getByTestId('photo-section')).toContainText('facultative');
    await choose(page, PHOTO);
    await expect(page.getByTestId('photo-preview')).toBeVisible();
    await expect(page.locator('[data-testid="photo-preview"] img')).toHaveJSProperty('complete', true);
    await page.getByTestId('f-photo-credit').fill('');
    await page.getByTestId('f-save').click();                                                       // sans crédit ni licence : refusé AVANT la création du produit
    await expect(page.getByTestId('form-problems')).toContainText('crédit');
    await expect(page.getByTestId('form-problems')).toContainText('licence');
    await page.getByTestId('f-photo-rep-model').click();
    await page.getByTestId('f-photo-alt').fill('Servomoteur de gouverne, vue de face');
    await page.getByTestId('f-photo-credit').fill('ReLoop Market (photographie de test)');
    await page.getByTestId('f-photo-license').fill('Photo propre du dépôt');
    await page.screenshot({ path: path.join(SHOTS, 'produit-creation-photo-formulaire.png') });
    await page.getByTestId('f-save').click();
    await expect(page.getByTestId('catalog-flash')).toContainText(code);
    await expect(page.getByTestId('catalog-flash')).not.toContainText('pas pu');
    await showRow(page, code);
    const row = page.getByTestId(`prow-${code}`);
    await expect(row.locator('img[src*="/v1/catalog/images/"]').first()).toBeVisible();
    expect(await loaded(page, `[data-testid="prow-${code}"] img[src*="/v1/catalog/images/"]`)).toBe(true);        // le fichier est réellement servi par la passerelle, sans jeton
    await row.getByTestId(`detail-${code}`).click();
    const panel = page.getByTestId(`detail-panel-${code}`);
    await expect(panel).toContainText('Photo du modèle');
    await expect(panel).toContainText('ReLoop Market (photographie de test)');
    await expect(panel).toContainText('licence : Photo propre du dépôt');
    await expect(panel).not.toContainText('Aucune photographie enregistrée');
    await page.screenshot({ path: path.join(SHOTS, 'produit-creation-photo-tableau.png') });
    // la boutique (autre application, autre client) montre la même photographie, lue sans jeton par la balise <img>
    const shopCtx = await browser.newContext({ baseURL: 'http://localhost:8081', viewport: { width: 1280, height: 900 } });
    const shop = await shopCtx.newPage();
    const traffic: string[] = [];                                                                     // diagnostic seulement : de quoi comprendre un échec rare, sans jeton ni donnée personnelle
    shop.on('response', (r) => { if (r.url().includes('/v1/catalog/')) traffic.push(`${new Date().toISOString()} ${r.status()} ${r.request().method()} ${r.url().replace(/\?.*$/, '').slice(-90)}`); });
    shop.on('requestfailed', (r) => traffic.push(`${new Date().toISOString()} ÉCHEC ${r.method()} ${r.url().replace(/\?.*$/, '').slice(-90)} ${r.failure()?.errorText ?? ''}`));
    await login(shop, 'customer.a');
    await shop.getByTestId('tab-catalog').click();
    await shop.getByTestId('catalog-search').fill(code);
    // l'image attendue est celle de LA référence créée : sa fiche dans les résultats, pas la première photo venue de la page
    const card = shop.getByTestId('catalog').locator('[data-testid^="product-"]').filter({ hasText: code });   // l'accueil reste monté derrière : on lit le catalogue
    await expect(card).toHaveCount(1, { timeout: 20_000 });
    const shopImg = card.locator('img[src*="/v1/catalog/images/"]');
    try {
      await expect(shopImg).toBeVisible({ timeout: 20_000 });
    } catch (error) {                                                                                  // l'assertion reste ENTIÈRE : on joint le constat avant de relancer l'erreur
      const lines = await shop.locator('body').innerText().catch(() => '');
      const rows = await shop.locator('img').evaluateAll((els) => els.map((el) => `${(el as HTMLImageElement).src.slice(-60)} complete=${(el as HTMLImageElement).complete} w=${(el as HTMLImageElement).naturalWidth}`)).catch(() => []);
      const probe = await shop.evaluate(async (c) => (await fetch(`/v1/catalog/images/${c}`, { method: 'HEAD' }).then((r) => r.status).catch(() => -1)), 'probe-inexistante').catch(() => -2);
      await test.info().attach('boutique-diagnostic.txt', { body: [`SKU ${code}`, `heure ${new Date().toISOString()}`, '--- trafic /v1/catalog ---', ...traffic, '--- images de la page ---', ...rows, `--- HEAD d'une image inexistante : ${probe}`, '--- texte visible (début) ---', lines.slice(0, 1500)].join('\n') });
      throw error;
    }
    await expect.poll(() => shopImg.evaluate((el) => (el as HTMLImageElement).naturalWidth), { timeout: 15_000 }).toBeGreaterThan(0);
    await shopImg.scrollIntoViewIfNeeded();
    await shop.screenshot({ path: path.join(SHOTS, 'produit-creation-photo-boutique.png') });
    await shopCtx.close();
    await panel.getByTestId(`photo-remove-${code}`).click();                                         // nettoyage ET parcours de retrait
    await expect(page.getByTestId(`detail-panel-${code}`)).toContainText('Aucune photographie enregistrée');
  });

  test('sans image : le produit se crée, la fiche affiche « Photo indisponible »', async ({ page }) => {
    const code = sku();
    await open(page);
    await fillProduct(page, code);
    await expect(page.getByTestId('f-photo-choose')).toBeVisible();                                  // aucun champ obligatoire tant qu'aucune image n'est choisie
    await page.getByTestId('f-save').click();
    await expect(page.getByTestId('catalog-flash')).toContainText(code);
    await showRow(page, code);
    await expect(page.getByTestId(`prow-${code}`).getByLabel(/Photo indisponible/).first()).toBeVisible();
    await page.getByTestId(`prow-${code}`).getByTestId(`detail-${code}`).click();
    await expect(page.getByTestId(`detail-panel-${code}`)).toContainText('Aucune photographie enregistrée');
  });

  test('choisir puis retirer l\'image avant l\'envoi : le produit est créé sans photographie, sans champ obligatoire', async ({ page }) => {
    const code = sku();
    await open(page);
    await fillProduct(page, code);
    await choose(page, PHOTO);
    await page.getByTestId('f-photo-clear').click();
    await expect(page.getByTestId('f-photo-choose')).toBeVisible();
    await page.getByTestId('f-save').click();
    await expect(page.getByTestId('catalog-flash')).toContainText(code);
    await showRow(page, code);
    await page.getByTestId(`prow-${code}`).getByTestId(`detail-${code}`).click();
    await expect(page.getByTestId(`detail-panel-${code}`)).toContainText('Aucune photographie enregistrée');
  });

  test('un fichier qui n\'est pas une image est refusé dès le choix, avec un message précis', async ({ page }) => {
    await open(page);
    await fillProduct(page, sku());
    await choose(page, { name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('ceci n\'est pas une image') });
    await expect(page.getByTestId('form-problems')).toContainText('JPEG, PNG ou WebP');
    await expect(page.getByTestId('f-photo-choose')).toBeVisible();
  });

  test('stockage d\'images indisponible : le produit est bien créé et le message le dit clairement', async ({ page }) => {
    const code = sku();
    await page.route('**/v1/catalog/products/*/images', (route) => route.fulfill({ status: 503, contentType: 'application/problem+json',
      body: JSON.stringify({ status: 503, code: 'image_storage_unavailable', title: 'Stockage d\'images indisponible', detail: 'Stockage d\'images indisponible : le produit peut être créé sans photographie.' }) }));
    await open(page);
    await fillProduct(page, code);
    await choose(page, PHOTO);
    await page.getByTestId('f-photo-credit').fill('ReLoop Market (test)');
    await page.getByTestId('f-photo-license').fill('Photo propre du dépôt');
    await page.getByTestId('f-save').click();
    await expect(page.getByTestId('catalog-flash')).toContainText('Produit créé, mais la photographie n\'a pas pu être envoyée');
    await showRow(page, code);                                                                       // la fiche existe bel et bien
  });

  test('droits : un analyste ne voit ni bouton de création ni bouton de retrait', async ({ page }) => {
    await loginAdminOk(page, 'analyst.demo', '/catalog');
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    await expect(page.getByTestId('new-product')).toHaveCount(0);
    await expect(page.locator('[data-testid^="photo-remove-"]')).toHaveCount(0);
  });
});
