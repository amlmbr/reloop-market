/**
 * Back-office : bibliothèque d'images partagée (ADR-040). Vrai navigateur, vraie passerelle, vrai MinIO. Trois choix d'image (bibliothèque, import, aucune), réutilisation sur un
 * second produit, remplacement, retrait sans supprimer l'image partagée, filtres et droits. Produits `RL-TST-*-E2E-LIB-*` purgés par le teardown ; l'image importée est retirée ici.
 */
import { expect, test, type Page } from '@playwright/test';
import zlib from 'node:zlib';
import { helper, login, loginAdminOk, e2eSku } from './../support.ts';

const sku = () => `${e2eSku('LIB')}-${Math.random().toString(16).slice(2, 8).toUpperCase()}`;

/** PNG de 48 × 48 pixels aléatoires : un contenu différent à chaque exécution, donc jamais confondu avec une image déjà présente dans la bibliothèque. */
function uniquePng(): Buffer {
  const size = 48;
  const rows = Buffer.alloc((size * 3 + 1) * size);
  for (let y = 0; y < size; y++) for (let x = 0; x < size * 3; x++) rows[y * (size * 3 + 1) + 1 + x] = Math.floor(Math.random() * 256);
  const chunk = (type: string, data: Buffer) => {
    const body = Buffer.concat([Buffer.from(type), data]);
    const out = Buffer.alloc(body.length + 8);
    out.writeUInt32BE(data.length, 0); body.copy(out, 4); out.writeUInt32BE(zlib.crc32(body), body.length + 4);
    return out;
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(size, 0); header.writeUInt32BE(size, 4); header[8] = 8; header[9] = 2;
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', header), chunk('IDAT', zlib.deflateSync(rows)), chunk('IEND', Buffer.alloc(0))]);
}

async function open(page: Page, user = 'catalog.demo') {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAdminOk(page, user, '/catalog');
  await expect(page.getByTestId('catalog-count')).toBeVisible();
}

async function fillProduct(page: Page, code: string) {
  await page.getByTestId('new-product').click();
  await page.getByTestId('f-sku').fill(code);
  await page.getByTestId('f-name').fill(`Pièce bibliothèque ${code.slice(-6)}`);
  await page.getByTestId('f-price').fill('42,00');
  await page.getByTestId('f-cat-ACCESSORY').click();
  await page.getByTestId('f-attr-accessory_type').fill('essai');
  await page.getByTestId('f-publish').click();
}

async function save(page: Page, code: string) {
  await page.getByTestId('f-save').click();
  await expect(page.getByTestId('catalog-flash')).toContainText(code);
}

async function detail(page: Page, code: string) {
  await page.getByTestId('catalog-search').fill(code);
  await expect(page.getByTestId(`prow-${code}`)).toBeVisible();
  const panel = page.getByTestId(`detail-panel-${code}`);
  if (!(await panel.isVisible())) await page.getByTestId(`detail-${code}`).click();
  return panel;
}

async function pick(page: Page, search: string, id?: string) {
  await page.getByTestId('f-photo-library').click();
  await page.getByTestId('library-search').fill(search);
  const item = id ? page.getByTestId(`library-item-${id}`) : page.locator('[data-testid^="library-item-"]').first();
  if (!id) await expect(page.locator('[data-testid^="library-item-"]')).toHaveCount(1);
  await item.click();
  await expect(page.getByTestId('photo-from-library')).toBeVisible();
}

async function shopCard(page: Page, browser: import('@playwright/test').Browser, code: string) {
  const ctx = await browser.newContext({ baseURL: 'http://localhost:8081', viewport: { width: 1280, height: 900 } });
  const shop = await ctx.newPage();
  await login(shop, 'customer.a');
  await shop.getByTestId('tab-catalog').click();
  await shop.getByTestId('catalog-search').fill(code);
  const card = shop.getByTestId('catalog').locator('[data-testid^="product-"]').filter({ hasText: code });
  await expect(card).toHaveCount(1, { timeout: 20_000 });
  return { card, close: () => ctx.close() };
}

test('choisir une image existante de la bibliothèque, puis la remplacer et la retirer', async ({ page, browser }) => {
  test.setTimeout(150_000);
  const code = sku();
  await open(page);
  await fillProduct(page, code);
  await pick(page, 'Connecteurs', 'RL-PH-05');
  await save(page, code);
  let panel = await detail(page, code);
  await expect(panel).toContainText('Photo illustrative de la famille');
  await expect(panel).toContainText('ITT Cannon');
  const first = await shopCard(page, browser, code);
  await expect(first.card.locator('img[src*="/photos/RL-PH-05"]')).toBeVisible();
  await first.close();

  await page.getByTestId(`edit-${code}`).click();
  await pick(page, 'Motoréducteurs', 'RL-PH-03');
  await save(page, code);
  panel = await detail(page, code);
  await expect(panel).toContainText('Ulfbastel');
  await expect(panel).not.toContainText('ITT Cannon');

  await page.getByTestId(`edit-${code}`).click();
  await page.getByTestId('f-photo-none').click();
  await save(page, code);
  await expect(await detail(page, code)).toContainText('Aucune photographie enregistrée');
});

test('importer une image, la réutiliser sur un second produit, la retirer du premier sans toucher au second', async ({ page }) => {
  test.setTimeout(150_000);
  const marker = `TST-${Math.random().toString(16).slice(2, 10)}`;
  const [a, b] = [sku(), sku()];
  await open(page);
  try {
    await fillProduct(page, a);
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.getByTestId('f-photo-choose').click()]);
    await chooser.setFiles({ name: 'essai.png', mimeType: 'image/png', buffer: uniquePng() });
    await page.getByTestId('f-photo-alt').fill('Image d’essai');
    await page.getByTestId('f-photo-credit').fill('Essai automatique');
    await page.getByTestId('f-photo-license').fill('Photo de test');
    await page.getByTestId('f-photo-manufacturer').fill(marker);
    await save(page, a);
    await expect(await detail(page, a)).toContainText('Essai automatique');

    await fillProduct(page, b);
    await pick(page, marker);
    await save(page, b);
    await expect(await detail(page, b)).toContainText('Essai automatique');

    const panel = await detail(page, a);
    await panel.getByTestId(`photo-remove-${a}`).click();
    await expect(panel).toContainText('Aucune photographie enregistrée');
    const kept = await detail(page, b);
    await expect(kept).toContainText('Essai automatique');
    await kept.getByTestId(`photo-remove-${b}`).click();
    await expect(kept).toContainText('Aucune photographie enregistrée');
  } finally {
    helper('library-delete', marker);
  }
});

test('un produit créé sans image affiche « Photo indisponible » en boutique', async ({ page, browser }) => {
  test.setTimeout(150_000);
  const code = sku();
  await open(page);
  await fillProduct(page, code);
  await page.getByTestId('f-photo-none').click();
  await save(page, code);
  await expect(await detail(page, code)).toContainText('Aucune photographie enregistrée');
  const shop = await shopCard(page, browser, code);
  await expect(shop.card).toContainText('Photo indisponible');
  await expect(shop.card.locator('img')).toHaveCount(0);
  await shop.close();
});

test('filtres de la bibliothèque et droits : le secteur filtre ; l’analyse ne crée rien ; seul l’administrateur gère les secteurs', async ({ page, browser }) => {
  test.setTimeout(150_000);
  await open(page);
  await page.getByTestId('new-product').click();
  await page.getByTestId('f-photo-library').click();
  await page.getByTestId('library-sector-AERONAUTICS').click();
  await expect(page.getByTestId('library-item-RL-PH-05')).toBeVisible();
  await expect(page.getByTestId('library-item-RL-PH-08')).toHaveCount(0);
  await page.getByTestId('library-category-SENSOR').click();
  await expect(page.getByTestId('library-item-RL-PH-05')).toHaveCount(0);
  await expect(page.getByTestId('library-item-RL-PH-01')).toBeVisible();
  await page.getByTestId('library-picker-close').click();
  await page.goto('/settings');
  await expect(page.getByTestId('settings-session')).toBeVisible();
  await expect(page.getByTestId('referentials-panel')).toHaveCount(0);

  const analyst = await (await browser.newContext({ baseURL: 'http://localhost:8082', viewport: { width: 1440, height: 900 } })).newPage();
  await open(analyst, 'analyst.demo');
  await expect(analyst.getByTestId('new-product')).toHaveCount(0);
  const admin = await (await browser.newContext({ baseURL: 'http://localhost:8082' })).newPage();
  await loginAdminOk(admin, 'admin.demo', '/settings');
  await expect(admin.getByTestId('referentials-panel')).toContainText('Électroménager');
});

test('une caractéristique laissée vide reste « Non renseigné » au back-office et en boutique, jamais zéro', async ({ page, browser }) => {
  test.setTimeout(150_000);
  const code = sku();
  await open(page);
  await page.getByTestId('new-product').click();
  await page.getByTestId('f-sku').fill(code);
  await page.getByTestId('f-name').fill(`Pompe sans fiche technique ${code.slice(-6)}`);
  await page.getByTestId('f-price').fill('42,00');
  await page.getByTestId('f-cat-PUMP').click();
  await page.getByTestId('f-publish').click();
  await page.getByTestId('f-photo-none').click();
  await save(page, code);
  const panel = await detail(page, code);
  await expect(panel).toContainText('Non renseigné');
  await expect(panel).not.toContainText(/(Tension|Débit|Pression)[^:]{0,30}:\s*0\b/);

  await page.getByTestId(`edit-${code}`).click();                                     // la modification ne doit rien inventer non plus
  await expect(page.getByTestId('f-attr-voltage')).toHaveValue('');
  await expect(page.getByTestId('f-attr-pressure')).toHaveValue('');
  await save(page, code);
  await expect(await detail(page, code)).toContainText('Non renseigné');

  const shop = await shopCard(page, browser, code);
  await shop.card.click();
  const sheet = shop.card.page();
  await expect(sheet.getByText('Non renseigné').first()).toBeVisible();
  const text = await sheet.locator('body').innerText();
  expect(text).toMatch(/Pression\s+Non renseigné/);
  expect(text).not.toMatch(/(Tension \(V\)|Débit \(L\/h\)|Pression)\s+(0|null)\b/);
  await shop.close();
});
