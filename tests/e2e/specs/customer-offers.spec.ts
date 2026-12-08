/** « Souvent acheté avec » et remises dans la boutique : fiche, panier, récapitulatif, commande. Les prix affichés viennent du serveur. */
import { test, expect } from '@playwright/test';
import { clickTab, helper, login, openProduct } from '../support.ts';

const eur = (n: string) => new RegExp(`${n}\\s*€`);
const shot = (name: string) => ({ path: `test-results/offres/${name}.png`, fullPage: true });

test('une remise publiée suit le client de la fiche au récapitulatif (catalogue de démonstration, sans commander)', async ({ page }) => {
  const pair = helper('offers-pair') as { trigger: number; name: string; offered: number; percent: number };
  await login(page);
  await openProduct(page, pair.trigger, pair.name);
  await expect(page.getByTestId(`together-discount-${pair.offered}`)).toContainText(`−${pair.percent} %`);
  await expect(page.getByTestId('together-note')).toContainText('simulés');
  await page.getByTestId('together-note').scrollIntoViewIfNeeded();
  await page.screenshot(shot('1-fiche'));
  await page.getByTestId(`together-add-${pair.offered}`).click();                 // ajoute les deux
  await expect(page.getByTestId(`together-add-${pair.offered}`)).toContainText('Déjà au panier');
  await page.goBack();
  await clickTab(page, 'tab-cart');
  await expect(page.getByTestId(`cart-line-${pair.trigger}`)).toBeVisible();
  await expect(page.getByTestId(`cart-discount-${pair.offered}`)).toContainText(`−${pair.percent} %`);
  await expect(page.getByTestId('cart-discount-total')).toBeVisible();
  await page.screenshot(shot('2-panier'));
  await page.getByTestId('go-checkout').click();
  await expect(page.getByTestId('checkout-discount')).toBeVisible();
  await page.screenshot(shot('3-recapitulatif'));
});

test('la commande est facturée au prix remisé, puis un complément reste remisé après l\'achat', async ({ page }) => {
  const p = helper('offers-setup') as { main: number; related: number; extra: number };
  await login(page);
  for (const [id, name] of [[p.main, 'E2E Remise principale'], [p.related, 'E2E Remise accessoire']] as const) {
    await openProduct(page, id, name);
    await page.getByTestId('add-to-cart').click();
    await expect(page.getByTestId('added-notice')).toBeVisible();
    await page.goBack();
  }
  // Seule la LISTE de suggestions est simulée : le modèle ne connaît pas des produits créés pour le test. La remise et le prix viennent du serveur réel.
  await page.route('**/v1/recommendations/basket**', (route) => route.fulfill({
    status: 200, contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
    body: JSON.stringify({ model_version: 'e2e', training_data: 'e2e', basket: [p.main], offers_available: true, score_note: 'e2e',
      items: [{ product_id: p.extra, sku: 'E2E', name: 'E2E Remise complément', category: 'PUMP', price_cents: 2000, score: 1, shared_equipment_models: [],
        discount_percent: 20, with_product_id: p.main, discounted_price_cents: 1600 }] }),
  }));
  await clickTab(page, 'tab-cart');
  await expect(page.getByTestId('cart-total')).toContainText(eur('108,99'));
  await page.getByTestId('go-checkout').click();
  await expect(page.getByTestId('checkout-total')).toContainText(eur('108,99'));
  await page.getByTestId('confirm-order').click();
  await expect(page.getByTestId('order-total')).toContainText(eur('108,99'));
  await expect(page.getByTestId(`order-discount-${p.related}`)).toContainText('−10 %');
  await expect(page.getByTestId(`together-discount-${p.extra}`)).toContainText('30 jours');
  await expect(page.getByTestId(`together-item-${p.extra}`)).toContainText(eur('16,00'));
  await page.screenshot(shot('4-commande'));
});
