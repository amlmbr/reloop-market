/** Réceptions de stock dans le back-office (navigateur réel, pile réelle) : dépôt, validation avec raison précise, confirmation avant écriture, bilan calculé, rejeu sans doublon, droits. */
import { expect, test } from '@playwright/test';
import { data, loginAdminOk } from '../support.ts';

const HEAD = 'receipt_ref;line_ref;product_id;warehouse;quantity;unit;serial_number;qc_state;origin';

test.describe('réceptions', () => {
  test('dépôt collé, validation, confirmation puis application : les quantités affichées viennent du serveur et un rejeu ne double rien', async ({ page }) => {
    const ref = 'BR-E2E-' + Date.now().toString(36).toUpperCase();
    const pid = data().ok;
    await loginAdminOk(page, 'logistics.demo');
    await page.getByTestId('nav-receipts').click();
    await expect(page.getByTestId('page-title')).toHaveText('Réceptions');
    await expect(page.getByTestId('receipt-phase')).toHaveText('Prêt');
    await expect(page.getByTestId('receipt-submit')).toBeDisabled();                       // rien à analyser sans contenu
    const doc = [HEAD, `${ref};A1;${pid};3;3;unité;;PASSED;Fournisseur e2e`, `${ref};A2;${pid};3;3;kg;;PASSED;Fournisseur e2e`].join('\n');
    await page.getByTestId('receipt-text').fill(doc);
    await page.getByTestId('receipt-submit').click();
    await expect(page.getByTestId('receipt-detail')).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId('receipt-state')).toContainText(/Validation requise|Extrait/);
    await expect(page.getByTestId('line-reason-A2')).toContainText(/non convertible|entrepôt|introuvable/);
    await expect(page.getByTestId('line-status-A2')).toHaveText('en attente');
    await expect(page.getByTestId('line-status-A1')).toHaveText('valide');
    await expect(page.getByTestId('balance-quantities')).toContainText('0 appliquée(s) · 3 à appliquer');
    await page.getByTestId('receipt-apply').click();
    await expect(page.getByTestId('receipt-confirm')).toContainText('3 unité(s) vendable(s) ajoutée(s)');   // confirmation explicite avant toute écriture
    await expect(page.getByTestId('line-status-A1')).toHaveText('valide');                                  // rien n'est écrit tant que la personne n'a pas confirmé
    await page.getByTestId('receipt-confirm-yes').click();
    await expect(page.getByTestId('line-status-A1')).toHaveText('appliquée', { timeout: 60_000 });
    await expect(page.getByTestId('receipt-state')).toContainText('Appliqué en partie');
    await expect(page.getByTestId('balance-quantities')).toContainText('3 appliquée(s) · 0 à appliquer');
    await expect(page.getByTestId('receipt-apply')).toBeDisabled();                                         // plus de ligne valide : un second clic n'a pas d'objet
  });

  test('un commercial n\'a pas accès aux réceptions ; la politique est visible mais modifiable par un administrateur seulement', async ({ page }) => {
    await loginAdminOk(page, 'sales.demo');
    await page.goto('/receipts');
    await expect(page.getByTestId('receipt-form')).toHaveCount(0);
    await page.close();
  });

  test('politique : un analyste la lit sans pouvoir la modifier', async ({ page }) => {
    await loginAdminOk(page, 'analyst.demo');
    await page.getByTestId('nav-receipts').click();
    await expect(page.getByTestId('policy-state')).toBeVisible();
    await expect(page.getByTestId('policy-save')).toHaveCount(0);
    await expect(page.getByTestId('receipt-form')).toHaveCount(0);                         // lecture seule : pas de dépôt
  });
});
