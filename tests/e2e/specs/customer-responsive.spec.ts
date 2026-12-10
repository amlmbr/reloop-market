/** Navigation responsive de la boutique : mode selon la largeur, tiroir, favoris, filtres, fiche produit (360 à 1440 px). */
import { test, expect, type Page } from '@playwright/test';
import { clippedElements, data, login } from '../support.ts';

/**
 * Navigation responsive et composants du front-office, vérifiés dans un vrai navigateur (Chromium) à plusieurs LARGEURS.
 * Ils ne prouvent rien sur Android/iOS (non exécutés).
 */
const SIZES = [{ w: 360, h: 740 }, { w: 390, h: 844 }, { w: 768, h: 1024 }, { w: 1024, h: 768 }, { w: 1440, h: 900 }];

async function openAs(page: Page, w: number, h: number) {
  await page.setViewportSize({ width: w, height: h });
  await login(page);
}

test.describe('coque responsive : le mode suit la largeur', () => {
  test('bureau (1440) : barre latérale persistante, aucune barre inférieure, barre du haut avec recherche et compte', async ({ page }) => {
    await openAs(page, 1440, 900);
    await expect(page.getByTestId('app-shell')).toHaveAttribute('data-breakpoint', 'desktop');
    await expect(page.getByTestId('sidebar')).toBeVisible();
    await expect(page.getByTestId('bottom-bar')).toHaveCount(0);
    await expect(page.getByTestId('burger')).toHaveCount(0);
    await expect(page.getByTestId('topbar-search')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Mes réparations' })).toBeVisible();
    // la route active est identifiée (état sélectionné + aria-current)
    await page.getByTestId('tab-catalog').click();
    await expect(page.getByTestId('tab-catalog')).toHaveAttribute('aria-current', 'page');
    await expect(page.getByTestId('tab-home')).not.toHaveAttribute('aria-current', 'page');
  });

  test('bureau : la barre latérale se réduit en rail d\'icônes et se déplie (bouton libellé)', async ({ page }) => {
    await openAs(page, 1440, 900);
    const sidebar = page.getByTestId('sidebar');
    const wide = (await sidebar.boundingBox())!.width;
    await page.getByRole('button', { name: 'Réduire le menu latéral' }).click();
    await expect.poll(async () => (await sidebar.boundingBox())!.width).toBeLessThan(wide - 100);
    await page.getByRole('button', { name: 'Déplier le menu latéral' }).click();
    await expect.poll(async () => (await sidebar.boundingBox())!.width).toBeGreaterThan(200);
  });

  test('tablette (768) : rail compact + burger, jamais de barre inférieure en double', async ({ page }) => {
    await openAs(page, 768, 1024);
    await expect(page.getByTestId('app-shell')).toHaveAttribute('data-breakpoint', 'tablet');
    expect((await page.getByTestId('sidebar').boundingBox())!.width).toBeLessThan(100);
    await expect(page.getByTestId('bottom-bar')).toHaveCount(0);
    await expect(page.getByTestId('burger')).toBeVisible();
  });

  test('téléphone (390) : barre inférieure de 5 destinations, pas de barre latérale, accès au reste par le burger', async ({ page }) => {
    await openAs(page, 390, 844);
    await expect(page.getByTestId('app-shell')).toHaveAttribute('data-breakpoint', 'phone');
    await expect(page.getByTestId('sidebar')).toHaveCount(0);
    const bar = page.getByTestId('bottom-bar');
    await expect(bar.getByRole('link')).toHaveCount(5);
    for (const name of ['Boutique', 'Favoris', 'Panier', 'Mes réparations', 'Profil']) await expect(bar.getByRole('link', { name })).toBeVisible();
    // pas de destination en double : le catalogue et les commandes ne sont que dans le tiroir
    await expect(bar.getByRole('link', { name: 'Mes commandes' })).toHaveCount(0);
    await page.getByTestId('burger').click();
    await expect(page.getByTestId('drawer-tab-catalog')).toBeVisible();
    await expect(page.getByTestId('drawer-tab-orders')).toBeVisible();
    await expect(page.getByTestId('drawer-tab-favorites')).toHaveCount(0);
  });

  test('tiroir : fermeture par Échap (focus rendu au burger), par le fond et par le bouton ; arrière-plan inerte tant qu\'il est ouvert', async ({ page }) => {
    await openAs(page, 390, 844);
    const burger = page.getByTestId('burger');
    await burger.click();
    await expect(page.getByTestId('drawer')).toBeVisible();
    expect(await page.evaluate(() => document.querySelector('[inert]') !== null)).toBe(true);
    await expect(page.getByTestId('drawer-close')).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('drawer')).toHaveCount(0);
    await expect(burger).toBeFocused();
    expect(await page.evaluate(() => document.querySelector('[inert]') !== null)).toBe(false);

    await burger.click();
    await page.getByTestId('drawer-scrim').click({ position: { x: 370, y: 400 } });
    await expect(page.getByTestId('drawer')).toHaveCount(0);

    await burger.click();
    await page.getByTestId('drawer-close').click();
    await expect(page.getByTestId('drawer')).toHaveCount(0);
  });

  test('tiroir : le focus clavier reste piégé dans le tiroir (Tab boucle)', async ({ page }) => {
    await openAs(page, 390, 844);
    await page.getByTestId('burger').click();
    await expect(page.getByTestId('drawer')).toBeVisible();
    for (let i = 0; i < 14; i++) {
      await page.keyboard.press('Tab');
      expect(await page.evaluate(() => !!document.activeElement?.closest('[data-testid="drawer"]')), `Tab n° ${i + 1} est sorti du tiroir`).toBe(true);
    }
  });

  test('tiroir : choisir une rubrique navigue et referme le tiroir', async ({ page }) => {
    await openAs(page, 390, 844);
    await page.getByTestId('burger').click();
    await page.getByTestId('drawer-tab-catalog').click();
    await expect(page.getByTestId('catalog')).toBeVisible();
    await expect(page.getByTestId('drawer')).toHaveCount(0);
    await expect(page.getByTestId('topbar-title')).toHaveText('Catalogue');
  });

  test('redimensionnement : la route, la recherche et le panier sont conservés quand on passe du bureau au téléphone', async ({ page }) => {
    await openAs(page, 1440, 900);
    await page.getByTestId('tab-catalog').click();
    await page.getByTestId('catalog-search').fill('pompe');
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByTestId('app-shell')).toHaveAttribute('data-breakpoint', 'phone');
    await expect(page.getByTestId('catalog')).toBeVisible();
    await expect(page.getByTestId('catalog-search')).toHaveValue('pompe');
    await expect(page.getByTestId('topbar-title')).toHaveText('Catalogue');
  });

  for (const { w, h } of SIZES) {
    test(`aucun débordement horizontal de la page à ${w} px (accueil, catalogue, fiche, favoris, aide)`, async ({ page }) => {
      await openAs(page, w, h);
      const check = async (label: string) => {
        await expect(page.getByTestId('app-shell')).toBeVisible();
        // sondage : une redirection de reconnexion peut détruire le contexte pendant la mesure
        await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), { message: `${label} déborde à ${w}px` }).toBeLessThanOrEqual(1);
        expect(await clippedElements(page), `${label} : contenu rogné à ${w}px`).toEqual([]);
      };
      await page.goto('/');
      await expect(page.getByTestId('home')).toBeVisible();
      await check('accueil');
      await page.goto('/catalog');
      await expect(page.getByTestId('catalog-count')).toBeVisible();
      await check('catalogue');
      await page.locator('[data-testid^="product-"]:not([data-testid^="product-price"])').first().click();
      await expect(page.getByTestId('product-name')).toBeVisible();
      await check('fiche produit');
      await page.goto('/favorites');
      await expect(page.getByTestId('favorites')).toBeVisible();
      await check('favoris');
      await page.goto('/help');
      await expect(page.getByTestId('help')).toBeVisible();
      await check('aide');
    });
  }
});

test.describe('catalogue : grille, filtres, favoris', () => {
  test('la grille s\'adapte à la largeur : 1 colonne à 390, plus de colonnes à 1440 ; filtres latéraux sur PC, feuille sur téléphone', async ({ page }) => {
    await openAs(page, 1440, 900);
    await page.goto('/catalog');
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    await expect(page.getByTestId('filters-panel')).toBeVisible();
    await expect(page.getByTestId('open-filters')).toHaveCount(0);
    const cards = page.locator('[data-testid^="product-"]:not([data-testid^="product-price"]):not([data-testid^="product-photo"]):not([data-testid^="product-sector"])');
    await expect(cards.first()).toBeVisible();
    const x = async () => new Set(await cards.evaluateAll((els) => els.slice(0, 8).map((e) => Math.round(e.getBoundingClientRect().left)))).size;
    expect(await x()).toBeGreaterThanOrEqual(3);
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByTestId('filters-panel')).toHaveCount(0);
    await expect(page.getByTestId('open-filters')).toBeVisible();
    await expect.poll(x).toBe(1);
  });

  test('téléphone : la feuille de filtres s\'ouvre, filtre réellement par catégorie (API), se ferme avec Échap, et « aucun résultat » propose de réinitialiser', async ({ page }) => {
    await openAs(page, 390, 844);
    await page.goto('/catalog');
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    await page.getByTestId('open-filters').click();
    await expect(page.getByTestId('filters-sheet')).toBeVisible();
    await page.getByTestId('cat-PUMP').click();
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('filters-sheet')).toHaveCount(0);
    await expect(page.getByTestId('open-filters')).toContainText('(1)');
    await expect(page.locator('[data-testid^="product-"]:not([data-testid^="product-price"])').first()).toContainText(/pompes/i);
    await page.getByTestId('catalog-search').fill('zzzz-introuvable');
    await expect(page.getByTestId('catalog-empty')).toBeVisible();
    await page.getByTestId('catalog-reset').click();
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    await expect(page.getByTestId('catalog-search')).toHaveValue('');
  });

  test('favoris : un clic sur le cœur n\'ouvre pas la fiche, la liste survit au rechargement, retrait et état vide', async ({ page }) => {
    await openAs(page, 1440, 900);
    await page.goto('/catalog');
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    const first = page.locator('[data-testid^="fav-"]').first();
    const id = (await first.getAttribute('data-testid'))!.replace('fav-', '');
    await first.click();
    await expect(page.getByTestId('catalog')).toBeVisible(); // pas de navigation vers la fiche
    await expect(page.getByTestId(`fav-${id}`)).toHaveAccessibleName(/Retirer .* des favoris/);
    await expect(page.getByTestId('tab-favorites')).toContainText('1');
    await page.reload();
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    await expect(page.getByTestId(`fav-${id}`)).toHaveAccessibleName(/Retirer .* des favoris/);
    await page.getByTestId('tab-favorites').click();
    await expect(page.getByTestId('favorites-count')).toContainText('1 favori');
    await expect(page.getByTestId(`product-${id}`)).toBeVisible();
    await page.getByTestId(`fav-${id}`).click();
    await expect(page.getByTestId('favorites-empty')).toBeVisible();
  });
});

test.describe('fiche produit', () => {
  test('téléphone : barre d\'achat fixe ancrée AU-DESSUS de la barre inférieure, rien n\'est masqué ; ajout au panier avec badge', async ({ page }) => {
    await openAs(page, 390, 844);
    await page.goto('/catalog');
    await page.getByTestId('catalog-search').fill('E2E');
    await page.getByTestId(`product-${data().ok}`).click();
    await expect(page.getByTestId('product-name')).toBeVisible();
    const sticky = page.getByTestId('sticky-purchase');
    await expect(sticky).toBeVisible();
    const sb = (await sticky.boundingBox())!;
    const bb = (await page.getByTestId('bottom-bar').boundingBox())!;
    expect(sb.y + sb.height, 'la barre d\'achat chevauche la barre inférieure').toBeLessThanOrEqual(bb.y + 1);
    // une seule action d'ajout (pas de doublon inline sur téléphone)
    await expect(page.getByTestId('add-to-cart')).toHaveCount(1);
    // le dernier bloc de la page peut défiler jusqu'au-dessus de la barre d'achat
    await page.getByTestId('product-compat').scrollIntoViewIfNeeded();
    const cb = (await page.getByTestId('product-compat').boundingBox())!;
    const sb2 = (await sticky.boundingBox())!;
    expect(cb.y + cb.height, 'contenu masqué par la barre d\'achat').toBeLessThanOrEqual(sb2.y + 2);
    await page.getByTestId('add-to-cart').click();
    await expect(page.getByTestId('added-notice')).toBeVisible();
    await expect(page.getByTestId('bottom-bar').getByRole('link', { name: /Panier, 1/ })).toBeVisible();
  });

  test('bureau : galerie à côté des informations ; « Photo indisponible » sans photographie autorisée', async ({ page }) => {
    await openAs(page, 1440, 900);
    await page.goto('/catalog');
    await page.getByTestId('catalog-search').fill('E2E');
    await page.getByTestId(`product-${data().ok}`).click();
    await expect(page.getByTestId('gallery')).toBeVisible();
    const g = (await page.getByTestId('gallery').boundingBox())!;
    const n = (await page.getByTestId('product-name').boundingBox())!;
    expect(n.x, 'les informations doivent être à droite de la galerie').toBeGreaterThan(g.x + g.width - 8);
    await expect(page.getByTestId('sticky-purchase')).toHaveCount(0);
    await expect(page.getByTestId('gallery-photo')).toContainText('Photo indisponible');   // aucun substitut : ni illustration, ni photo d'une autre référence
    await expect(page.getByTestId('photo-none')).toContainText('Aucune photographie autorisée');
    await expect(page.getByTestId('gallery-zoom')).toHaveCount(0);
  });

  test("bureau : photo illustrative d'une famille — libellée, créditée, zoom au clavier avec retour du focus", async ({ page }) => {
    await openAs(page, 1440, 900);
    await page.goto('/catalog');
    await page.getByTestId('catalog-search').fill('Calculateur de gestion moteur');
    await page.getByText('Calculateur de gestion moteur (FADEC)').first().click();
    await expect(page.getByTestId('gallery')).toBeVisible();
    const img = page.getByTestId('gallery-photo').getByRole('img').first();
    await expect(img).toBeVisible();
    // dimensions réservées et ratio conservé (jamais rogné ni déformé)
    const m = await page.getByTestId('gallery-photo').evaluate((el) => { const i = el.querySelector('img')!; const bg = i.previousElementSibling as HTMLElement; const r = el.getBoundingClientRect(); return { ok: i.naturalWidth > 0, ratio: Math.abs(r.width / r.height - i.naturalWidth / i.naturalHeight), size: getComputedStyle(bg).backgroundSize }; });
    expect(m.ok, 'fichier chargé').toBe(true);
    expect(m.ratio, 'cadre au ratio du fichier (pas de décalage de mise en page)').toBeLessThan(0.05);
    expect(m.size).toBe('contain');
    await expect(page.getByTestId('photo-credit')).toContainText('Photo illustrative');
    await expect(page.getByTestId('photo-credit')).toContainText('Crédit');
    await expect(page.getByTestId('photo-exact-unavailable')).toBeVisible();
    // zoom : ouverture au clavier, Échap ferme, le focus revient au bouton
    await page.getByTestId('gallery-zoom').focus();
    await page.keyboard.press('Enter');
    await expect(page.getByTestId('gallery-dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('gallery-dialog')).toHaveCount(0);
    await expect(page.getByTestId('gallery-zoom')).toBeFocused();
  });
});

test.describe('réduction des animations', () => {
  test('avec « réduire les animations », le tiroir et les retours restent pleinement utilisables', async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
    const page = await ctx.newPage();
    await login(page);
    await page.getByTestId('burger').click();
    await expect(page.getByTestId('drawer')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('drawer')).toHaveCount(0);
    await ctx.close();
  });
});
