/**
 * Paiement par page hébergée (Stripe, mode test) dans la boutique WEB : commande -> redirection vers la page de paiement -> carte de test -> retour -> commande payée.
 * Ignoré par défaut (le paiement est simulé). Pour le lancer avec le faux serveur local : RELOOP_E2E_STRIPE=1, payment-service en mode stripe et profil stripe-stub
 * (voir tests/integration/services/test_stripe_flow.py). Avec le vrai Stripe, la page est celle de Stripe : seul le remplissage du formulaire change.
 */
import { test, expect, type Page } from '@playwright/test';
import { clickTab, data, login, openProduct } from '../support.ts';

test.skip(!process.env.RELOOP_E2E_STRIPE, 'paiement simulé par défaut : définir RELOOP_E2E_STRIPE=1 avec le fournisseur stripe');

async function toCheckout(page: Page) {
  await login(page);
  await openProduct(page, data().ok, "E2E Pompe d'essai OK");
  await page.getByTestId('add-to-cart').click();
  await expect(page.getByTestId('added-notice')).toBeVisible();
  await clickTab(page, 'tab-cart');
  await page.getByTestId('go-checkout').click();
  await expect(page.getByTestId('checkout')).toContainText('page sécurisée');
}

test('la commande part vers la page de paiement, une carte refusée la laisse en attente, la carte de test la règle', async ({ page }) => {
  await toCheckout(page);
  await page.getByTestId('confirm-order').click();
  await page.waitForURL(/\/pay\/cs_test_/, { timeout: 30_000 });            // page hébergée par le fournisseur : on a quitté la boutique
  await page.getByTestId('card-number').fill('4000 0000 0000 9995');
  await page.getByTestId('pay-button').click();
  await expect(page.getByText('insufficient funds')).toBeVisible();
  await page.getByTestId('card-number').fill('4242 4242 4242 4242');
  await page.getByTestId('pay-button').click();
  await page.waitForURL(/\/order\/\d+/, { timeout: 60_000 });                // /payment/return relit le paiement puis ouvre le suivi
  await expect(page.getByTestId('order-title')).toBeVisible();
  await expect(page.getByTestId('order-message')).toContainText('Paiement accepté', { timeout: 30_000 });
  await expect(page.getByTestId('order-ticket')).toContainText(/LIV-\d{8}-[A-Z0-9]{6}/);
  await expect(page.getByTestId('order-pay')).toHaveCount(0);
});

test('revenu sans payer, le client retrouve « Payer maintenant » dans le suivi de la commande', async ({ page }) => {
  await toCheckout(page);
  await page.getByTestId('confirm-order').click();
  await page.waitForURL(/\/pay\/cs_test_/, { timeout: 30_000 });
  await page.getByText('Retour à la boutique').click();                      // annulation chez le fournisseur : retour avec result=cancel
  await page.waitForURL(/\/order\/\d+/, { timeout: 60_000 });
  await expect(page.getByTestId('order-pay')).toBeVisible();
  await expect(page.getByTestId('order-pay-now')).toBeVisible();
  await page.getByTestId('order-pay-now').click();
  await page.waitForURL(/\/pay\/cs_test_/, { timeout: 30_000 });
  await page.getByTestId('card-number').fill('4242 4242 4242 4242');
  await page.getByTestId('pay-button').click();
  await page.waitForURL(/\/order\/\d+/, { timeout: 60_000 });
  await expect(page.getByTestId('order-message')).toContainText('Paiement accepté', { timeout: 30_000 });
});
