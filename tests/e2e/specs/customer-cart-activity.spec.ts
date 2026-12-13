/** Activité du panier (ADR-039) dans la boutique réelle : chaque changement du panier d'un client connecté est signalé au serveur (qui publie `cart.updated`).
 *  Prouve : un signal regroupé par changement, sans prix ni identifiant de client, accepté par la passerelle (202) ; « Retirer » signale un panier vide ;
 *  un panier simplement restauré au chargement ne signale rien. Le panier est vidé en fin de test : un panier laissé plein serait signalé « abandonné » au bout de 30 minutes. */
import { test, expect } from '@playwright/test';
import { clickTab, helper, login, openProduct } from '../support.ts';

type Signal = { url: string; headers: Record<string, string>; body: { items: { product_id: number; quantity: number }[] } };

test('un client connecté signale son panier, sans prix ni identifiant ; le retirer signale un panier vide', async ({ page }) => {
  const pair = helper('offers-pair') as { trigger: number; name: string };
  const signals: Signal[] = [];
  page.on('request', (r) => { if (r.url().endsWith('/v1/carts/activity') && r.method() === 'POST') signals.push({ url: r.url(), headers: r.headers(), body: JSON.parse(r.postData() ?? '{}') }); });
  await login(page);
  await openProduct(page, pair.trigger, pair.name);
  const added = page.waitForResponse((r) => r.url().endsWith('/v1/carts/activity') && r.request().method() === 'POST');
  await page.getByTestId('add-to-cart').click();
  await expect(page.getByTestId('added-notice')).toBeVisible();
  expect((await added).status()).toBe(202);
  expect(signals).toHaveLength(1);
  expect(signals[0].body).toEqual({ items: [{ product_id: pair.trigger, quantity: 1 }] });          // ni prix, ni identifiant de client
  expect(signals[0].headers['idempotency-key']).toMatch(/^cart-/);
  expect(signals[0].headers['authorization']).toMatch(/^Bearer /);

  await page.goBack();
  await clickTab(page, 'tab-cart');
  const emptied = page.waitForResponse((r) => r.url().endsWith('/v1/carts/activity') && r.request().method() === 'POST');
  await page.getByTestId(`cart-remove-${pair.trigger}`).click();
  expect((await emptied).status()).toBe(202);
  expect(signals).toHaveLength(2);
  expect(signals[1].body).toEqual({ items: [] });
  await expect(page.getByTestId('cart-empty')).toBeVisible();
});

test("ouvrir la boutique avec un panier déjà enregistré dans le navigateur n'est pas une activité : rien n'est signalé", async ({ page }) => {
  const pair = helper('offers-pair') as { trigger: number; name: string };
  await page.addInitScript((id) => {
    localStorage.setItem('reloop.cart.v1', JSON.stringify([{ productId: id, sku: 'E2E-RESTORED', name: 'Panier restauré', priceCents: 1000, quantity: 1 }]));
  }, pair.trigger);
  let sent = 0;
  page.on('request', (r) => { if (r.url().endsWith('/v1/carts/activity')) sent += 1; });
  await login(page);
  await expect(page.getByTestId('tab-cart')).toBeVisible();
  await page.waitForTimeout(3500);          // plus que le délai de regroupement (2 s)
  expect(sent).toBe(0);
});

test('deux onglets du même client modifient le panier : chaque signal est accepté avec sa propre clé, aucun n\'est perdu ni fusionné', async ({ page, context }) => {
  const pair = helper('offers-pair') as { trigger: number; name: string };
  const seen: { key: string; status: number; items: { product_id: number; quantity: number }[] }[] = [];
  const watch = (p: typeof page) => p.on('response', async (r) => {
    if (r.url().endsWith('/v1/carts/activity') && r.request().method() === 'POST') {
      seen.push({ key: r.request().headers()['idempotency-key'], status: r.status(), items: JSON.parse(r.request().postData() ?? '{}').items });
    }
  });
  watch(page);
  await login(page);
  await openProduct(page, pair.trigger, pair.name);
  await page.getByTestId('add-to-cart').click();                                                      // onglet A : {trigger × 1}
  await expect.poll(() => seen.length).toBe(1);
  const tabB = await context.newPage();                                                               // onglet B : même navigateur, même session
  watch(tabB);
  await tabB.goto('/');
  await tabB.getByTestId('home-signin').click();                                                      // jetons en mémoire : l'onglet se reconnecte par la session Keycloak déjà ouverte (sans mot de passe)
  await expect(tabB.getByTestId('home-catalog')).toBeVisible();
  await clickTab(tabB, 'tab-cart');
  await expect(tabB.getByTestId(`cart-line-${pair.trigger}`)).toBeVisible();                          // le panier enregistré est restauré dans B
  await tabB.getByTestId(`cart-plus-${pair.trigger}`).click();                                         // B : {trigger × 2}
  await expect.poll(() => seen.length).toBe(2);
  await page.goBack();
  await clickTab(page, 'tab-cart');
  await page.getByTestId(`cart-plus-${pair.trigger}`).click();                                         // A (état en mémoire resté à × 1) : {trigger × 2}
  await expect.poll(() => seen.length).toBe(3);
  expect(seen.map((s) => s.status)).toEqual([202, 202, 202]);
  expect(new Set(seen.map((s) => s.key)).size).toBe(3);                                               // trois clés distinctes : aucun rejeu, aucune fusion
  expect(seen[1].items).toEqual([{ product_id: pair.trigger, quantity: 2 }]);
  await tabB.getByTestId(`cart-remove-${pair.trigger}`).click();                                       // nettoyage : un panier laissé plein finirait en alerte
  await page.getByTestId(`cart-remove-${pair.trigger}`).click();
  await expect.poll(() => seen.length).toBe(5);
  expect(seen[3].items).toEqual([]);
  expect(seen[4].items).toEqual([]);
  expect(seen.map((s) => s.status)).toEqual([202, 202, 202, 202, 202]);
});
