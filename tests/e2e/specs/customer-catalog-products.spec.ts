/**
 * Front-office : catalogue et fiche produit : filtre par SECTEUR et par catégorie exécutés par l'API, recherche par référence, tri par référence, cartes (secteur, marque,
 * disponibilité Stock, illustration étiquetée), fiche (identité de la référence, caractéristiques, compatibilités avec source et état de validation, demande de réparation),
 * panneau de filtres sur téléphone. Données amorcées (automobile, aéronautique civile, industrie) : aucune donnée créée ici.
 */
import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { clippedElements, login } from '../support.ts';

const here = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(here, '..', '..', '..', 'docs', 'evidence', 'cloture-20261120', 'captures');
fs.mkdirSync(SHOTS, { recursive: true });

const count = async (page: Page) => Number(/(\d+) référence/.exec(await page.getByTestId('catalog-count').innerText())![1]);

test.describe('Catalogue client : secteurs, références, fiche', () => {
  test('bureau : filtre par secteur et par catégorie (API), recherche par référence, tri par référence, réinitialisation ; cartes illustrées ; capture', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await login(page);
    await page.getByTestId('tab-catalog').click();
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    const all = await count(page);
    await page.getByTestId('sector-AERONAUTICS').click();
    await expect.poll(() => count(page)).toBe(10);
    for (const card of await page.locator('[data-testid^="product-sector-"]').all()) await expect(card).toHaveText('Aéronautique civile');
    await page.getByTestId('cat-SENSOR').click();
    await expect.poll(() => count(page)).toBe(2);
    await expect(page.getByText('Photo illustrative').first()).toBeVisible();                      // photo de famille étiquetée comme telle
    await expect(page.getByText('Photo indisponible').first()).toBeVisible();                       // référence sans photographie autorisée : absence explicite
    await page.screenshot({ path: path.join(SHOTS, 'catalogue-client-bureau-secteur.png') });
    await page.getByTestId('filters-reset').click();
    await expect.poll(() => count(page)).toBe(all);
    await page.getByTestId('sector-AUTOMOTIVE').click();
    await expect.poll(() => count(page)).toBe(10);
    await page.getByTestId('sort-SKU_ASC').click();
    await expect.poll(async () => { const skus = (await page.locator('[data-testid^="product-"]').allInnerTexts()).map((t) => /Réf\. (RL-[A-Z0-9-]+)/.exec(t)?.[1]).filter(Boolean) as string[]; return skus.length > 1 && JSON.stringify(skus) === JSON.stringify([...skus].sort()); }).toBe(true);   // tri par référence exécuté par l'API
    await page.getByTestId('filters-reset').click();
    await page.getByTestId('catalog-search').fill('RL-AUTBRD-0001');                              // recherche par référence (SKU)
    await expect.poll(() => count(page)).toBe(1);
    await expect(page.locator('[data-testid^="product-"]').first()).toContainText('RL-AUTBRD-0001');
    await page.getByTestId('catalog-search').fill('FAB-introuvable');
    await expect(page.getByTestId('catalog-empty')).toBeVisible();
    await page.getByTestId('catalog-reset').click();
    await expect.poll(() => count(page)).toBe(all);
  });

  test('fiche : identité de la référence (secteur, famille, marque, référence fabricant), caractéristiques, compatibilités sourcées, demande de réparation, retour au catalogue', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await login(page);
    await page.getByTestId('tab-catalog').click();
    await page.getByTestId('catalog-search').fill('RL-AERBRD-0001');
    const card = page.locator('[data-testid^="product-"]').first();
    await expect(card).toContainText('RL-AERBRD-0001');
    await card.click();
    await expect(page.getByTestId('product-name')).toBeVisible();
    const identity = page.getByTestId('product-identity');
    await expect(identity).toContainText('Aéronautique civile');
    await expect(identity).toContainText('Aviation légère et régionale');
    await expect(identity).toContainText('Aerolis');
    await expect(identity).toContainText('MR-');                                                   // référence fabricant connue pour cette carte électronique
    await expect(page.getByTestId('product-attributes')).toContainText('Révision');
    const compat = page.getByTestId('product-compat');
    await expect(compat).toContainText('source : fiche technique synthétique');
    await expect(compat.getByText(/Validée|Non validée/).first()).toBeVisible();
    await expect(page.locator('[data-testid^="availability-"]:visible').first()).toBeVisible();
    await page.screenshot({ path: path.join(SHOTS, 'fiche-produit-bureau.png'), fullPage: true });
    await page.getByTestId('product-repair').click();
    await expect(page).toHaveURL(/\/repairs/);
  });

  test('référence sans descripteur : libellé « Non renseigné » plutôt qu\'un champ vide (jeu historique sans marque connue)', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await login(page);
    await page.getByTestId('tab-catalog').click();
    await page.getByTestId('catalog-search').fill('RL-AUTACC-0001');
    await expect.poll(() => count(page)).toBe(1);                                                  // la recherche (différée de 300 ms) est appliquée avant de cliquer
    await page.locator('[data-testid^="product-"]').first().click();
    const identity = page.getByTestId('product-identity');
    await expect(identity).toContainText('Référence fabricant');
    await expect(identity.getByText('Non renseigné')).toBeVisible();                              // pas de référence fabricant pour un accessoire
  });

  test('téléphone : filtres dans une feuille avec secteur, cartes sans débordement, fiche lisible ; capture', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await login(page);
    await page.getByTestId('burger').click();
    await page.getByTestId('drawer-tab-catalog').click();
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    await page.getByTestId('open-filters').click();
    await expect(page.getByTestId('filters-sheet')).toBeVisible();
    await page.getByTestId('sector-AERONAUTICS').click();
    await page.getByTestId('filters-apply').click();
    await expect.poll(() => count(page)).toBe(10);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await clippedElements(page)).toEqual([]);
    await page.screenshot({ path: path.join(SHOTS, 'catalogue-client-mobile-secteur.png') });
    await page.locator('[data-testid^="product-"]').first().click();
    await expect(page.getByTestId('product-identity')).toBeVisible();
    expect(await clippedElements(page)).toEqual([]);
    await page.screenshot({ path: path.join(SHOTS, 'fiche-produit-mobile.png'), fullPage: true });
  });
});
