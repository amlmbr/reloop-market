/** Suivi d'une commande sur carte : le livreur prend le colis, lance le trajet de démonstration, le client voit sa position évoluer. */
import { expect, test } from '@playwright/test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { clickTab, data, helper, login, loginAdminOk, openProduct } from '../support.ts';

const SHOTS = path.join(path.dirname(fileURLToPath(import.meta.url)), '../../../docs/evidence/experience-20261217/captures');

test('commande, e-mail capté, prise en charge, position du livreur visible sur la carte du client', async ({ page, browser }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1440, height: 900 });       // la barre basse du téléphone n'a pas d'onglet Catalogue
  await login(page);
  await openProduct(page, data().ok, "E2E Pompe d'essai OK");
  await page.getByTestId('add-to-cart').first().click();
  await clickTab(page, 'tab-cart');
  await page.getByTestId('go-checkout').click();
  await page.getByTestId('confirm-order').click();
  await expect(page.getByTestId('order-ticket')).toBeVisible({ timeout: 60_000 });
  const orderId = Number(/(\d+)/.exec(await page.getByTestId('order-title').innerText())![1]);
  const ticket = /LIV-[\w-]+/.exec(await page.getByTestId('order-ticket').innerText())![0];

  // la logistique prépare et affecte la livraison (API) ; le livreur prend le colis à l'écran et lance le trajet de démonstration
  helper('prepare', String(orderId));
  helper('delivery-steps', String(orderId), 'ready,assign');

  const courier = await (await browser.newContext({ baseURL: 'http://localhost:8082', viewport: { width: 390, height: 844 } })).newPage();
  await loginAdminOk(courier, 'courier.a', '/courier');
  await courier.getByText(ticket).first().click();
  await courier.getByTestId('mission-pickup').click();
  await courier.getByTestId('simulate-route').click();
  await expect(courier.getByTestId('location-state')).toContainText('envoi', { timeout: 30_000 });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(page.getByTestId('live-tracking')).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId('tracking-simulated')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId('tracking-map-courier')).toBeVisible();
  const first = await page.getByTestId('tracking-map').getAttribute('aria-label');
  await expect.poll(async () => page.getByTestId('tracking-map').getAttribute('aria-label'), { timeout: 40_000 }).not.toBe(first);   // le livreur s'est rapproché
  await page.getByTestId('live-tracking').scrollIntoViewIfNeeded();
  // le fond de carte vient d'OpenStreetMap : on vérifie que les tuiles sont réellement chargées (demande un accès Internet)
  await expect.poll(() => page.evaluate(() => { const i = Array.from(document.querySelectorAll<HTMLImageElement>('img[data-tile]')); return i.length > 0 && i.every((x) => x.complete && x.naturalWidth === 256); }), { timeout: 30_000 }).toBe(true);
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(SHOTS, 'suivi-client-telephone.png') });
  await courier.getByTestId('location-sharing').scrollIntoViewIfNeeded();
  await courier.screenshot({ path: path.join(SHOTS, 'suivi-livreur-telephone.png') });
});

test('« Ma livraison en direct » est en tête de Mon espace (carte, ou explication si rien n\'est en route) et n\'encombre pas Mes commandes', async ({ page }) => {
  await login(page);
  await page.goto('/orders');
  await expect(page.getByTestId('orders')).toBeVisible();
  await expect(page.getByTestId('live-delivery-card')).toHaveCount(0);        // Mes commandes : la liste seulement
  await page.goto('/dashboard');
  const card = page.getByTestId('live-delivery-card');
  const empty = page.getByTestId('live-delivery-empty');
  await expect(card.or(empty)).toBeVisible({ timeout: 30_000 });
  if (await card.isVisible()) {
    await expect(page.getByTestId('live-delivery-text')).toContainText(/en route|apporte|colis/i);
    await expect(page.getByTestId('live-delivery-map')).toBeVisible();
    await page.getByTestId('live-delivery-open').click();
    await expect(page.getByTestId('live-tracking')).toBeVisible({ timeout: 30_000 });
  }
});

test('Mes commandes : « Annuler la commande » tant que le livreur n\'a pas pris le colis (remboursement), plus ensuite', async ({ page }) => {
  const cancellable = helper('order', 'customer', data().ok, 1) as { id: number };
  const shipped = helper('order', 'customer', data().ok, 1) as { id: number };
  helper('ship', String(shipped.id));                                                // préparée puis expédiée : le colis est parti
  await login(page);
  await page.goto('/orders');
  await expect(page.getByTestId(`order-${cancellable.id}`)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId(`order-cancel-${cancellable.id}`)).toBeVisible();
  await expect(page.getByTestId(`order-cancel-${shipped.id}`)).toHaveCount(0);       // pas de bouton une fois le colis pris
  await expect(page.getByTestId(`order-cancel-closed-${shipped.id}`)).toContainText('plus possible');
  await page.getByTestId(`order-cancel-${cancellable.id}`).click();
  await expect(page.getByTestId('cancel-dialog')).toBeVisible();
  await page.getByTestId('cancel-reason-CHANGED_MIND').click();
  await page.getByTestId('cancel-confirm').click();
  await expect(page.getByTestId('cancel-dialog')).toHaveCount(0, { timeout: 30_000 });
  await expect(page.getByTestId(`order-${cancellable.id}`)).toContainText(/Annulée|Annulation/, { timeout: 30_000 });
  await expect(page.getByTestId(`order-cancel-${cancellable.id}`)).toHaveCount(0);
});
