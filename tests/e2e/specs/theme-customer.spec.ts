/** Thème clair / sombre de la boutique : bascule sur la page de connexion, thème sombre par défaut si le système est sombre, bascule depuis la barre du haut une fois connecté. */
import { expect, test, type Page } from '@playwright/test';
import { login } from '../support.ts';

const DARK_BG = 'rgb(14, 21, 18)';
const LIGHT_BG = 'rgb(248, 245, 236)';
const bodyBg = (page: Page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
const themeAttr = (page: Page) => page.evaluate(() => document.documentElement.getAttribute('data-theme'));

test.describe('Thème clair / sombre : boutique', () => {
  test.use({ colorScheme: 'light' });

  test('porte de connexion (Mes commandes) : bascule, couleur de fond réelle et mémorisation', async ({ page }) => {
    await page.goto('/orders');
    await page.getByTestId('signin-gate').waitFor();
    expect(await bodyBg(page)).toBe(LIGHT_BG);
    await page.getByTestId('signin-theme-toggle').click();
    await expect.poll(() => bodyBg(page)).toBe(DARK_BG);
    await page.reload();
    await page.getByTestId('signin-gate').waitFor();
    expect(await themeAttr(page)).toBe('dark');
  });

  test('connecté : bascule depuis la barre du haut, le fond change réellement', async ({ page }) => {
    await login(page, 'customer.a', 'tab-account', 'account-username');
    await page.getByTestId('topbar-theme-toggle').click();
    await expect.poll(() => themeAttr(page)).toBe('dark');
    await expect.poll(() => bodyBg(page)).toBe(DARK_BG);                 // la transition de couleur dure 220 ms : on attend la valeur finale
    await page.getByTestId('topbar-theme-toggle').click();
    await expect.poll(() => themeAttr(page)).toBe('light');
  });
});

test.describe('Thème : préférence système sombre', () => {
  test.use({ colorScheme: 'dark' });
  test('sans choix mémorisé, la boutique démarre en sombre', async ({ page }) => {
    await page.goto('/orders');
    await page.getByTestId('signin-gate').waitFor();
    expect(await themeAttr(page)).toBe('dark');
    expect(await bodyBg(page)).toBe(DARK_BG);
  });
});
