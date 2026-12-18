/** Parcours boutique : accès, catalogue, panier, commande idempotente, suivi, erreurs, accessibilité. */
import { test, expect, type Page } from '@playwright/test';
import { data, helper, login } from '../support.ts';

/** Ouvre une référence d'essai : recherche « E2E » (nos produits sont triés en premier), puis clic sur la carte par identifiant. */
async function openProduct(page: Page, id: number, name: string) {
  await page.getByTestId('tab-catalog').click();
  await page.getByTestId('catalog-search').fill('E2E');
  const card = page.getByTestId(`product-${id}`);
  await expect(card).toBeVisible();
  await card.click();
  await expect(page.getByTestId('product-name')).toContainText(name);
}

const addToCart = async (page: Page) => { await page.getByTestId('add-to-cart').click(); await expect(page.getByTestId('added-notice')).toBeVisible(); };
/** Depuis la fiche produit (écran empilé, sans barre d'onglets) : accès direct au panier via la confirmation d'ajout. */
const goCart = async (page: Page) => { await page.getByTestId('go-to-cart').click(); await expect(page.getByTestId('tab-cart')).toBeVisible(); };
const eur = (n: string) => new RegExp(`${n}\\s*€`);

test.describe('accès et connexion', () => {
  test('accueil : photo réelle légendée, trois secteurs avec nombre réel de références, engagements de confiance', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByTestId('hero-art')).toBeVisible();
    await expect(page.getByTestId('hero-photo').getByRole('img', { name: /Connecteur circulaire multibroches/ }).first()).toBeVisible();
    await expect(page.getByTestId('hero-caption')).toContainText("pas une référence du catalogue");   // photo de famille : jamais présentée comme la pièce vendue
    await expect(page.getByTestId('trust-strip')).toContainText('Rien sans votre accord');
    for (const s of ['AUTOMOTIVE', 'AERONAUTICS', 'INDUSTRIAL']) {
      await expect(page.getByTestId(`home-sector-${s}`)).toBeVisible();
      await expect(page.getByTestId(`home-sector-photo-${s}`).getByRole('img').first()).toBeVisible();
    }
    await expect(page.getByTestId('home-cat-PUMP')).toBeVisible();   // familles : simples filtres, sans illustration dessinée
  });

  test('l\'accueil s\'affiche sans connexion et n\'invente aucune donnée de réparation', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByTestId('home')).toBeVisible();
    await expect(page.getByTestId('home-repairs')).toContainText("Rien n'est réservé sans votre accord");
    await expect(page.getByTestId('home-cat-PUMP')).toBeVisible();
  });

  test('sans connexion : catalogue et fiches publiés consultables ; commandes et espace personnel exigent une connexion', async ({ page }) => {
    await page.goto('/');
    await page.getByTestId('tab-catalog').click();
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    await expect(page.getByTestId('signin-gate')).toHaveCount(0);
    await expect(page.getByText('Disponibilité après connexion').first()).toBeVisible();   // ni stock ni quantité sans compte
    await page.getByTestId('tab-orders').click();
    await expect(page.getByTestId('signin-gate')).toBeVisible();
  });

  test('mauvais mot de passe : refusé par Keycloak, aucune session dans l\'application', async ({ page }) => {
    await page.goto('/');
    await page.getByTestId('home-signin').click();
    await page.locator('#username').fill('customer.a');
    await page.locator('#password').fill('mot-de-passe-incorrect');
    await page.locator('#kc-login').click();
    await expect(page.locator('#input-error, .pf-m-error, [id*="error"]').first()).toBeVisible();
    expect(page.url()).toContain('localhost:18080'); // reste sur la page de connexion
  });

  test('connexion annulée (retour arrière) : l\'application reste déconnectée', async ({ page }) => {
    await page.goto('/');
    await page.getByTestId('home-signin').click();
    await expect(page.locator('#username')).toBeVisible();
    await page.goBack();
    await expect(page.getByTestId('home-signin')).toBeVisible();
  });

  test('connexion PKCE réussie, aucun jeton dans le stockage du navigateur, déconnexion', async ({ page }) => {
    await login(page);
    const storage = await page.evaluate(() => JSON.stringify({ l: { ...localStorage }, s: { ...sessionStorage } }));
    expect(storage).not.toMatch(/eyJ[A-Za-z0-9_-]{10,}\./); // aucun JWT (access, refresh ou ID token) persisté
    expect(storage).not.toMatch(/access_token|refresh_token|id_token/);
    await page.getByTestId('signout').click();
    await expect(page.getByTestId('home-signin')).toBeVisible({ timeout: 30_000 });
    await page.getByTestId('tab-orders').click();
    await expect(page.getByTestId('signin-gate')).toBeVisible();
  });

  test('un rechargement restaure la session sans jeton stocké (redirection silencieuse prompt=none)', async ({ page }) => {
    await login(page); // se termine sur l'onglet Compte
    await page.reload();
    await expect(page.getByTestId('account-username')).toContainText('customer.a', { timeout: 30_000 }); // restauré ET ramené sur la même page
    const storage = await page.evaluate(() => JSON.stringify({ l: { ...localStorage }, s: { ...sessionStorage } }));
    expect(storage).not.toMatch(/eyJ[A-Za-z0-9_-]{10,}\./);
  });
});

test.describe('catalogue', () => {
  test('liste paginée, recherche, filtre, tri, disponibilité issue de l\'API', async ({ page }) => {
    await login(page);
    await page.getByTestId('tab-catalog').click();
    await expect(page.getByTestId('catalog-count')).toBeVisible();
    const total = Number(((await page.getByTestId('catalog-count').innerText()).match(/(\d+) référence/) ?? [])[1]);
    expect(total).toBeGreaterThan(20); // le client ne voit que le catalogue publié et actif
    await expect(page.locator('[data-testid^="availability-"]').first()).toBeVisible();

    await page.getByTestId('page-next').click();
    await expect(page.getByTestId('catalog-count')).toContainText('page 2');

    await page.getByTestId('catalog-search').fill('E2E');
    await expect(page.getByTestId(`product-${data().ok}`)).toBeVisible();
    await page.getByTestId('catalog-search').fill('');
    await page.getByTestId('cat-SENSOR').click();
    await expect(page.getByTestId('catalog-count')).toContainText('page 1');
    // la liste se rafraîchit après le clic sur le filtre : on attend la valeur attendue plutôt qu'une première lecture (course avec l'ancien affichage)
    await expect.poll(async () => (await page.locator('[data-testid^="product-"]').allInnerTexts()).join(' '), { timeout: 15_000 }).toMatch(/capteur|Sonde/i);

    await page.getByTestId('cat-all').click();
    await page.getByTestId('sort-PRICE_ASC').click();
    await expect(page.getByTestId('catalog-count')).toContainText('page 1');
    // Les données précédentes restent affichées pendant le rechargement : on attend que la liste soit réellement triée par prix croissant.
    await expect.poll(async () => {
      const prices = (await page.locator('[data-testid^="product-price-"]').allInnerTexts()).map((t) => Number(t.replace(/[^\d,]/g, '').replace(',', '.')));
      return prices.length > 1 && prices.every((v, i) => i === 0 || prices[i - 1] <= v);
    }, { timeout: 20_000 }).toBe(true);
  });

  test('recherche sans résultat : état vide explicite', async ({ page }) => {
    await login(page);
    await page.getByTestId('tab-catalog').click();
    await page.getByTestId('catalog-search').fill('zzzzintrouvable');
    await expect(page.getByTestId('catalog-empty')).toBeVisible();
  });

  test('un client ne voit jamais un brouillon ni une référence archivée du jeu de données', async ({ page }) => {
    await login(page);
    await page.getByTestId('tab-catalog').click();
    await page.getByTestId('catalog-search').fill('réf. PMP');
    // les ids 1028 (archivée), 1029 et 1030 (brouillons) n'apparaissent pas
    for (const id of [1028, 1029, 1030]) await expect(page.getByTestId(`product-${id}`)).toHaveCount(0);
  });

  test('fiche produit : caractéristiques, compatibilité, absence de photo signalée explicitement', async ({ page }) => {
    await login(page);
    await openProduct(page, data().ok, "E2E Pompe d'essai OK");
    await expect(page.getByTestId('product-price')).toContainText(eur('50,00'));
    await expect(page.getByTestId('product-attributes')).toContainText('Tension');
    await expect(page.getByTestId('product-compat')).toBeVisible();
    await expect(page.getByTestId('product').getByText('Photo indisponible').first()).toBeVisible();   // produit de test sans photographie autorisée : aucun substitut
    await expect(page.getByTestId('product').getByTestId('availability-in')).toBeVisible();
  });

  test('fiche d\'une référence inexistante : message clair', async ({ page }) => {
    await login(page);
    await page.evaluate(() => (window as any).history.pushState({}, '', '/product/999999'));
    await page.reload();
    await expect(page.getByTestId('product-missing')).toBeVisible({ timeout: 30_000 });
  });
});

test.describe('panier et commande', () => {
  test('ajout au panier avec retour visuel, quantités, total estimé, retrait', async ({ page }) => {
    await login(page);
    await openProduct(page, data().ok, "E2E Pompe d'essai OK");
    await page.getByTestId('qty-plus').click();
    await expect(page.getByTestId('qty-value')).toHaveText('2');
    await addToCart(page);
    await goCart(page);
    await expect(page.getByTestId('tab-cart')).toContainText('2'); // badge du panier
    await expect(page.getByTestId('cart-total')).toContainText(eur('100,00'));
    await page.getByTestId(`cart-plus-${data().ok}`).click();
    await expect(page.getByTestId('cart-total')).toContainText(eur('150,00'));
    await expect(page.getByText(/Estimation : le prix et le stock sont revérifiés/)).toBeVisible();
    await page.getByTestId(`cart-remove-${data().ok}`).click();
    await expect(page.getByTestId('cart-empty')).toBeVisible();
  });

  test('l\'ajout au panier fonctionne aussi quand l\'utilisateur réduit les animations', async ({ browser }) => {
    const ctx = await browser.newContext({ reducedMotion: 'reduce' });
    const page = await ctx.newPage();
    await login(page);
    await openProduct(page, data().ok, "E2E Pompe d'essai OK");
    await addToCart(page);
    await ctx.close();
  });

  test('stock insuffisant signalé dans le panier, commande bloquée, ajustement proposé', async ({ page }) => {
    await login(page);
    await openProduct(page, data().low, 'stock faible');
    await expect(page.getByTestId('product').getByTestId('availability-low')).toContainText('3');
    await addToCart(page);
    await goCart(page);
    for (let i = 0; i < 3; i++) await page.getByTestId(`cart-plus-${data().low}`).click(); // 4 > 3 disponibles
    await expect(page.getByTestId(`cart-short-${data().low}`)).toContainText('3 disponibles');
    await expect(page.getByTestId('go-checkout')).toBeDisabled();
    await page.getByRole('button', { name: 'Ajuster à 3' }).click();
    await expect(page.getByTestId('go-checkout')).toBeEnabled();
  });

  test('commande réussie : total serveur, panier vidé, suivi PAID, historique, liste des commandes', async ({ page }) => {
    const before = Number(helper('orders-count', data().ok).count);
    await login(page);
    await openProduct(page, data().ok, "E2E Pompe d'essai OK");
    await addToCart(page);
    await goCart(page);
    await page.getByTestId('go-checkout').click();
    await expect(page.getByTestId('checkout')).toContainText('SIMULÉ');
    await page.getByTestId('confirm-order').click();
    await expect(page.getByTestId('order')).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId('order-status-PAID')).toBeVisible();
    await expect(page.getByTestId('order-total')).toContainText(eur('50,00'));
    await expect(page.getByTestId('order-message')).toContainText('Paiement accepté');
    await expect(page.getByTestId('order-history')).toContainText('Payée');
    expect(Number(helper('orders-count', data().ok).count)).toBe(before + 1);
    await page.getByTestId('order-to-orders').click();
    await expect(page.getByTestId('orders')).toBeVisible();
    await expect(page.getByTestId('orders').locator('[data-testid^="order-"]').first()).toBeVisible();
    await page.getByTestId('tab-cart').click();
    await expect(page.getByTestId('cart-empty')).toBeVisible(); // panier vidé après une commande aboutie
  });

  test('paiement refusé : message clair, stock rendu, panier conservé', async ({ page }) => {
    await login(page);
    await openProduct(page, data().decline, 'refus');
    await addToCart(page);
    await goCart(page);
    await page.getByTestId('go-checkout').click();
    await page.getByTestId('confirm-order').click();
    await expect(page.getByTestId('order-status-PAYMENT_FAILED')).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId('order-message')).toContainText('Le stock réservé a été rendu');
    await page.getByTestId('back-to-cart').click();
    await expect(page.getByTestId(`cart-line-${data().decline}`)).toBeVisible(); // panier conservé pour réessayer
    await page.getByTestId(`cart-remove-${data().decline}`).click();
  });

  test('stock épuisé entre-temps : commande annulée côté serveur, message explicite', async ({ page }) => {
    await login(page);
    await openProduct(page, data().low, 'stock faible');
    await page.getByTestId('qty-plus').click();
    await page.getByTestId('qty-plus').click();
    await addToCart(page); // 2 sur 3 disponibles
    await goCart(page);
    helper('order', 'customer_b', data().low, 2); // un autre client prend le stock pendant ce temps
    await page.getByTestId('go-checkout').click();
    await page.getByTestId('confirm-order').click();
    await expect(page.getByTestId('order-status-CANCELLED')).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId('order-message')).toContainText('stock insuffisant');
    await page.getByTestId('back-to-cart').click();
    await page.getByTestId(`cart-remove-${data().low}`).click();
  });

  test('produit archivé pendant que le panier est ouvert : ligne signalée et commande bloquée', async ({ page }) => {
    await login(page);
    await openProduct(page, data().archive, 'archivée');
    await page.getByTestId('product').getByTestId(`fav-${data().archive}`).click();
    await addToCart(page);
    helper('archive', data().archive);
    await page.getByTestId('tab-cart').click();   // pas via le message d'ajout, qui disparaît au bout de 8 s alors que l'archivage (processus Python) peut durer plus longtemps
    await expect(page.getByTestId('cart')).toBeVisible();
    await expect(page.getByTestId(`cart-unavailable-${data().archive}`)).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId('go-checkout')).toBeDisabled();
    await page.getByTestId(`cart-remove-${data().archive}`).click();
    await page.getByTestId('tab-favorites').click();               // la référence retirée du catalogue est signalée, puis enlevable
    await expect(page.getByTestId('favorites-missing')).toContainText('1 référence', { timeout: 30_000 });
    await page.getByTestId('favorites-remove-missing').click();
    await expect(page.getByTestId('favorites-empty')).toBeVisible();
  });

  test('réponse de création perdue (timeout) : résultat inconnu annoncé, relance de la MÊME demande, une seule commande', async ({ page }) => {
    await login(page);
    await openProduct(page, data().ok, "E2E Pompe d'essai OK");
    await addToCart(page);
    await goCart(page);
    await page.getByTestId('go-checkout').click();
    const before = Number(helper('orders-count', data().ok).count);
    let dropped = false;
    await page.route('**/v1/orders', async (route) => {
      if (route.request().method() !== 'POST' || dropped) return route.continue();
      dropped = true;
      await route.fetch(); // le serveur traite la commande…
      await route.abort('timedout'); // …mais la réponse n'arrive jamais au navigateur
    });
    await page.getByTestId('confirm-order').click();
    await expect(page.getByTestId('checkout-unknown')).toContainText('Nous ne savons pas');
    await page.getByTestId('confirm-order').click(); // même Idempotency-Key
    await expect(page.getByTestId('order')).toBeVisible({ timeout: 30_000 });
    expect(Number(helper('orders-count', data().ok).count)).toBe(before + 1); // pas de doublon
  });

  test('commande d\'un autre client : introuvable', async ({ page }) => {
    const other = helper('order', 'customer_b', data().ok, 1) as { id: number };
    await login(page);
    await page.evaluate((id) => (window as any).history.pushState({}, '', `/order/${id}`), other.id);
    await page.reload();
    await expect(page.getByTestId('order-missing')).toBeVisible({ timeout: 30_000 });
  });
});

test.describe('états d\'erreur et accessibilité', () => {
  test('service indisponible : erreur visible avec nouvelle tentative explicite', async ({ page }) => {
    await login(page);
    await page.route('**/v1/orders**', (r) => r.fulfill({ status: 503, headers: { 'access-control-allow-origin': 'http://localhost:8081' }, contentType: 'application/problem+json', body: JSON.stringify({ status: 503, code: 'UPSTREAM_UNAVAILABLE', title: 'Service Unavailable', correlation_id: 'e2e-corr-1' }) }));
    await page.goto('/orders');                                        // chargement neuf : aucune liste déjà en mémoire
    await expect(page.getByTestId('orders-error')).toContainText('momentanément indisponible');
    await expect(page.getByTestId('orders-error')).toContainText('e2e-corr-1');
    await page.unroute('**/v1/orders**');
    await page.getByRole('button', { name: 'Réessayer' }).click();
    await expect(page.getByTestId('orders-error')).toHaveCount(0);
  });

  test('limitation d\'appels (429) : message avec délai', async ({ page }) => {
    await login(page);
    await page.route('**/v1/orders**', (r) => r.fulfill({ status: 429, headers: { 'retry-after': '4', 'access-control-allow-origin': 'http://localhost:8081', 'access-control-expose-headers': 'Retry-After' }, contentType: 'application/problem+json', body: JSON.stringify({ status: 429, code: 'RATE_LIMITED', title: 'Too Many Requests' }) }));
    await page.goto('/orders');
    await expect(page.getByTestId('orders-error')).toContainText('4 s');
  });

  test('navigation clavier : focus visible sur les boutons et activation par Entrée', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByTestId('home-signin')).toBeVisible(); // la session est résolue : le bouton existe
    for (let i = 0; i < 20; i++) {
      await page.keyboard.press('Tab');
      if (await page.evaluate(() => (document.activeElement as HTMLElement | null)?.dataset?.testid === 'home-signin')) break;
    }
    const outline = await page.evaluate(() => { const e = document.activeElement as HTMLElement; const c = getComputedStyle(e); return `${e.dataset.testid} ${c.outlineStyle} ${c.outlineWidth}`; });
    expect(outline).toMatch(/home-signin solid 3px/); // l'anneau de focus du bouton est visible
    await page.keyboard.press('Enter');
    await expect(page.locator('#username')).toBeVisible({ timeout: 30_000 });
  });

  // L'ancien test « pas de défilement horizontal » (3 largeurs) est remplacé par customer-responsive.spec.ts (5 largeurs, 5 pages, + comportements de navigation).
});
