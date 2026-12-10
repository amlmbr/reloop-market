/** Livraison dans la boutique : ticket, suivi, annulation avec motif avant la prise en charge du colis, puis plus d'annulation possible. */
import { test, expect } from '@playwright/test';
import { clickTab, data, helper, login } from '../support.ts';

const order = (qty = 1) => helper('order', 'customer', data().ok, qty) as { id: number; status: string };

test('le ticket de livraison apparaît ; l\'annulation exige un motif, rembourse et clôt la commande', async ({ page }) => {
  const { id } = order();
  await login(page);
  await clickTab(page, 'tab-orders');
  await expect(page.getByTestId(`order-ticket-${id}`)).toContainText(/LIV-\d{8}-[A-Z0-9]{6}/);       // le ticket est déjà dans la liste
  await page.getByTestId(`order-${id}`).click();
  await expect(page.getByTestId('order-ticket')).toContainText(/LIV-\d{8}-[A-Z0-9]{6}/);
  await expect(page.getByTestId('order-tracking')).toContainText('Ticket de livraison émis');

  await page.getByTestId('cancel-order').click();
  await expect(page.getByTestId('cancel-confirm')).toBeDisabled();                                    // pas de motif : pas d'annulation
  await page.getByTestId('cancel-reason-OTHER').click();
  await expect(page.getByTestId('cancel-confirm')).toBeDisabled();                                    // « autre » exige un texte
  await page.getByTestId('cancel-reason-text').fill('Commande en double');
  await expect(page.getByTestId('cancel-confirm')).toBeEnabled();
  await page.getByTestId('cancel-confirm').click();

  await expect(page.getByTestId('order-message')).toContainText('Commande annulée avant la prise en charge', { timeout: 30_000 });
  await expect(page.getByTestId('order-message')).toContainText('remboursé');
  await expect(page.getByTestId('order-tracking')).toContainText('Annulation demandée');
  await expect(page.getByTestId('order-tracking')).toContainText('Commande en double');
  await expect(page.getByTestId('cancel-order')).toHaveCount(0);
});

test('une fois le colis pris par le livreur, l\'annulation n\'est plus proposée', async ({ page }) => {
  const { id } = order();
  helper('ship', id);
  await login(page);
  await clickTab(page, 'tab-orders');
  await page.getByTestId(`order-${id}`).click();
  await expect(page.getByTestId('order-tracking')).toContainText('Colis pris en charge par le livreur');
  await expect(page.getByTestId('cancel-closed')).toBeVisible();
  await expect(page.getByTestId('cancel-order')).toHaveCount(0);
});

test('le client suit l\'affectation, la tentative échouée (type d\'incident) et la livraison, sans jamais voir le livreur ; plus d\'annulation après la prise en charge', async ({ page }) => {
  const { id } = order();
  helper('prepare', id);
  helper('delivery-steps', id, 'ready,assign');
  await login(page);
  await clickTab(page, 'tab-orders');
  await page.getByTestId(`order-${id}`).click();
  await expect(page.getByTestId('order-tracking')).toContainText('Colis prêt à partir');
  await expect(page.getByTestId('order-tracking')).toContainText('Un livreur est affecté à votre colis');
  await expect(page.getByTestId('cancel-order')).toBeVisible();                                         // affectée mais pas encore prise en charge : annulation encore possible
  helper('delivery-steps', id, 'pickup,start,incident');
  await page.reload();
  await expect(page.getByTestId('order-tracking')).toContainText('Tentative de livraison échouée — destinataire absent', { timeout: 30_000 });
  await expect(page.getByTestId('cancel-closed')).toBeVisible();
  await expect(page.getByTestId('order-shipment')).not.toContainText('Camille');                       // aucune information privée du livreur
  await expect(page.getByTestId('order-shipment')).not.toContainText('personne sur place');            // la note du livreur reste interne
  helper('delivery-steps', id, 'retry,confirm');
  await page.reload();
  await expect(page.getByTestId('order-tracking')).toContainText('Livré', { timeout: 30_000 });
  await expect(page.getByTestId('order-tracking')).toContainText('Livraison en cours');
});
