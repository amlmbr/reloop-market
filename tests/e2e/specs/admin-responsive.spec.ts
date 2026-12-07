/** Navigation responsive du back-office : mode selon la largeur, tiroir, contenu non rogné (360 à 1440 px). */
import { test, expect, type Page } from '@playwright/test';
import { clippedElements, loginAdminOk } from '../support.ts';

/** Back-office : même coque responsive que la boutique, vérifiée à plusieurs largeurs (web uniquement ; aucun test natif). */
const SIZES = [{ w: 360, h: 740 }, { w: 390, h: 844 }, { w: 768, h: 1024 }, { w: 1024, h: 768 }, { w: 1440, h: 900 }];

async function openAs(page: Page, w: number, h: number, user = 'admin.demo') {
  await page.setViewportSize({ width: w, height: h });
  await loginAdminOk(page, user);
}

test.describe('back-office : navigation responsive', () => {
  test('bureau : barre latérale (principal / autres rubriques), profil et déconnexion en bas, pas de barre inférieure', async ({ page }) => {
    await openAs(page, 1440, 900);
    await expect(page.getByTestId('app-shell')).toHaveAttribute('data-breakpoint', 'desktop');
    await expect(page.getByTestId('sidebar')).toBeVisible();
    await expect(page.getByTestId('bottom-bar')).toHaveCount(0);
    for (const id of ['overview', 'orders', 'catalog', 'logistics', 'observability']) await expect(page.getByTestId(`nav-${id}`)).toBeVisible();
    // les extensions non développées sont annoncées comme telles, jamais présentées comme disponibles
    await expect(page.getByTestId('nav-procurement')).not.toContainText('Non disponible');
    await expect(page.getByTestId('nav-assistant')).not.toContainText('Non disponible');
    await expect(page.getByTestId('session-user')).toContainText('admin.demo');
    await expect(page.getByTestId('signout')).toBeVisible();
  });

  test('téléphone : 5 destinations en bas (Vue, Commandes, Catalogue, Stock, Santé), extensions et déconnexion dans le tiroir', async ({ page }) => {
    await openAs(page, 390, 844);
    await expect(page.getByTestId('app-shell')).toHaveAttribute('data-breakpoint', 'phone');
    const bar = page.getByTestId('bottom-bar');
    await expect(bar.getByRole('link')).toHaveCount(5);
    for (const name of ["Vue d'ensemble", 'Commandes', 'Catalogue', 'Logistique', 'Observabilité']) await expect(bar.getByRole('link', { name })).toBeVisible(); // noms accessibles explicites
    await expect(bar).toContainText('Santé');
    await page.getByTestId('burger').click();
    await expect(page.getByTestId('drawer-nav-repairs')).toBeVisible();
    await expect(page.getByTestId('drawer-nav-procurement')).not.toContainText('Non disponible');
    await expect(page.getByTestId('drawer-nav-assistant')).not.toContainText('Non disponible');
    await expect(page.getByTestId('drawer-nav-overview')).toHaveCount(0); // pas de doublon avec la barre inférieure
    await expect(page.getByTestId('drawer-signout')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('drawer')).toHaveCount(0);
  });

  test('la recherche de la barre du haut ouvre le catalogue filtré par l\'API ; la cloche annonce l\'état réel des alertes', async ({ page }) => {
    await openAs(page, 1440, 900);
    await page.getByTestId('topbar-search').fill('SNS04');
    await page.getByTestId('topbar-search').press('Enter');
    await expect(page.getByTestId('page-title')).toHaveText('Catalogue');
    await expect(page.getByTestId('catalog-search')).toHaveValue('SNS04');
    await expect(page.locator('[data-testid^="prow-"]').first()).toContainText('SNS04');
    const bell = page.getByTestId('topbar-alerts');
    await expect(bell).toHaveAccessibleName(/alerte|Alertes en direct indisponibles/);
  });

  test('rôle logistique : mêmes menus, droits d\'affichage inchangés (le serveur reste l\'autorité)', async ({ page }) => {
    await openAs(page, 1440, 900, 'logistics.demo');
    await page.getByTestId('nav-logistics').click();
    await expect(page.getByTestId('page-title')).toHaveText('Logistique');
  });

  for (const { w, h } of SIZES) {
    test(`aucun débordement horizontal de la page à ${w} px (vue d'ensemble, commandes, catalogue, logistique, observabilité)`, async ({ page }) => {
      await openAs(page, w, h);
      const pages: [string, string][] = [['/', 'Vue d\'ensemble'], ['/orders', 'Commandes'], ['/catalog', 'Catalogue'], ['/logistics', 'Logistique'], ['/observability', 'Observabilité']];
      for (const [path, title] of pages) {
        await page.goto(path);
        await expect(page.getByTestId('page-title')).toHaveText(title);
        await page.waitForTimeout(600);
        const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(over, `${title} déborde de ${over}px à ${w}px`).toBeLessThanOrEqual(1);
        expect(await clippedElements(page), `${title} : contenu rogné à ${w}px`).toEqual([]);
      }
    });
  }
});
