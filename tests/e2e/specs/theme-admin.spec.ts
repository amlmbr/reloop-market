/** Thème clair / sombre du back-office : bascule sur la page de connexion de l'application ET sur la page Keycloak, mémorisation au rechargement, bascule depuis la barre du haut une fois connecté,
 * couleur de fond réellement changée (pas seulement un attribut), nom accessible et état `aria-pressed`. Chromium, applications exportées, Keycloak réel. */
import { expect, test, type Page } from '@playwright/test';
import { loginAdminOk } from '../support.ts';

const DARK_BG = 'rgb(14, 21, 18)';
const LIGHT_BG = 'rgb(248, 245, 236)';
const bodyBg = (page: Page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
const themeAttr = (page: Page) => page.evaluate(() => document.documentElement.getAttribute('data-theme'));

test.use({ colorScheme: 'light' });

test.describe('Thème clair / sombre : back-office', () => {
  test('page de connexion : bascule clair → sombre, état accessible, mémorisation au rechargement', async ({ page }) => {
    await page.goto('/');
    await page.getByTestId('signin-gate').waitFor();
    expect(await themeAttr(page)).toBe('light');
    expect(await bodyBg(page)).toBe(LIGHT_BG);
    const t = page.getByTestId('signin-theme-toggle');
    await expect(t).toHaveAttribute('aria-pressed', 'false');
    await expect(t).toHaveAccessibleName('Passer au thème sombre');
    await t.click();
    await expect(t).toHaveAttribute('aria-pressed', 'true');
    await expect(t).toHaveAccessibleName('Passer au thème clair');
    await expect.poll(() => bodyBg(page)).toBe(DARK_BG);
    await page.reload();
    await page.getByTestId('signin-gate').waitFor();
    expect(await themeAttr(page)).toBe('dark');                         // le choix est mémorisé
    expect(await bodyBg(page)).toBe(DARK_BG);
  });

  test('sans choix mémorisé, le thème suit le système (sombre) ; un choix explicite l’emporte', async ({ browser }) => {
    const ctx = await browser.newContext({ colorScheme: 'dark', baseURL: 'http://localhost:8082' });
    const page = await ctx.newPage();
    await page.goto('/');
    await page.getByTestId('signin-gate').waitFor();
    expect(await themeAttr(page)).toBe('dark');
    await page.getByTestId('signin-theme-toggle').click();               // l'utilisateur choisit « clair » malgré le système sombre
    await expect.poll(() => themeAttr(page)).toBe('light');
    await page.reload();
    await page.getByTestId('signin-gate').waitFor();
    expect(await themeAttr(page)).toBe('light');
    await ctx.close();
  });

  test('page de connexion Keycloak : bouton clair / sombre, champs lisibles dans les deux thèmes', async ({ page }) => {
    await page.goto('/');
    await page.getByTestId('signin-button').click();
    await page.locator('#username').waitFor();
    const tog = page.locator('#rl-theme-toggle');
    await expect(tog).toBeVisible();
    await expect(tog).toHaveAttribute('aria-pressed', 'false');
    await tog.click();
    await expect(tog).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(() => page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe(DARK_BG);
    await expect.poll(() => page.evaluate(() => getComputedStyle(document.querySelector('#username')!).color)).toBe('rgb(233, 238, 242)');   // texte clair sur fond sombre (plus de champ sombre sur carte claire)
    await tog.click();
    await expect.poll(() => page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe(LIGHT_BG);
  });

  test('connecté : la barre du haut bascule le thème sans recharger la page ; la navigation conserve le choix', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await page.getByTestId('topbar-theme-toggle').click();
    await expect.poll(() => themeAttr(page)).toBe('dark');
    await expect.poll(() => bodyBg(page)).toBe(DARK_BG);
    await page.getByTestId('nav-orders').click();
    await expect(page.getByTestId('page-title')).toHaveText('Commandes');
    expect(await themeAttr(page)).toBe('dark');                          // pas de retour au clair en changeant de page
    await expect(page.getByTestId('topbar-theme-toggle')).toHaveAttribute('aria-pressed', 'true');
    await page.getByTestId('topbar-theme-toggle').click();
    await expect.poll(() => themeAttr(page)).toBe('light');
  });

  test('mouvement réduit : le basculement ne lance aucune transition', async ({ browser }) => {
    const ctx = await browser.newContext({ reducedMotion: 'reduce', baseURL: 'http://localhost:8082' });
    const page = await ctx.newPage();
    await page.goto('/');
    await page.getByTestId('signin-gate').waitFor();
    await page.getByTestId('signin-theme-toggle').click();
    expect(await page.evaluate(() => document.documentElement.classList.contains('rl-theme-anim'))).toBe(false);
    await ctx.close();
  });
});
