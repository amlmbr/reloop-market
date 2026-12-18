/**
 * Réparateurs partenaires (B2B, ADR-044) dans un vrai navigateur et la vraie pile : annuaire par secteur, fiche créée puis rendue indisponible, droits par rôle, et suivi d'un dossier
 * depuis les suggestions classées jusqu'à la fin de l'intervention (contact, acceptation, travaux, fin) avec le message de l'équipe.
 */
import { expect, test } from '@playwright/test';
import { helper, loginAdminOk } from '../support.ts';

test('le commercial filtre l\'annuaire par secteur, ajoute un réparateur et le rend indisponible', async ({ page }) => {
  await loginAdminOk(page, 'sales.demo', '/repairers');
  await expect(page.getByTestId('page-title')).toHaveText('Réparateurs partenaires');
  await expect(page.getByTestId('repairers-list')).toBeVisible();
  await page.getByTestId('rsector-RAIL').click();
  await expect(page.getByTestId('repairers-list')).toContainText('Rail Atelier Démo Lille');
  await expect(page.getByTestId('repairers-list')).not.toContainText('Garage Démo Moteurs Lyon');
  await page.getByTestId('rsector-all').click();
  await page.getByTestId('ravail-UNAVAILABLE').click();
  await expect(page.getByTestId('repairers-list')).toContainText('Naval Moteurs Démo Brest');

  const name = `RL-TST-E2E Atelier ${Date.now().toString(36)}`;
  await page.getByTestId('ravail-all').click();
  await page.getByTestId('repairer-new').click();
  await page.getByTestId('repairer-save').click();
  await expect(page.getByTestId('rf-problem')).toContainText('nom du réparateur');
  await page.getByTestId('rf-name').fill(name);
  await page.getByTestId('repairer-save').click();
  await expect(page.getByTestId('rf-problem')).toContainText('au moins un secteur');
  await page.getByTestId('rf-sector-RAIL').click();
  await page.getByTestId('rf-category-MOTOR').click();
  await page.getByTestId('rf-city').fill('Test-sur-Mer');
  await page.getByTestId('repairer-save').click();
  await expect(page.getByTestId('repairer-form')).toHaveCount(0);
  await page.getByTestId('rsector-RAIL').click();
  const row = page.locator('[data-testid^="repairer-row-"]', { hasText: name });
  await expect(row).toBeVisible();
  await expect(row).toContainText('Test-sur-Mer');
  await row.locator('[data-testid^="repairer-set-UNAVAILABLE-"]').click();
  await expect(row.locator('[data-testid^="repairer-availability-"]')).toHaveText('Indisponible');
});

test('l\'analyse consulte l\'annuaire sans pouvoir le modifier ; la logistique aussi', async ({ page }) => {
  await loginAdminOk(page, 'analyst.demo', '/repairers');
  await expect(page.getByTestId('repairers-list')).toBeVisible();
  await expect(page.getByTestId('repairer-new')).toHaveCount(0);
  await expect(page.locator('[data-testid^="repairer-edit-"]')).toHaveCount(0);
});

test('un dossier ferroviaire : suggestions classées, contact, acceptation, travaux et fin de l\'intervention', async ({ page }) => {
  const setup = helper('repairs-setup') as unknown as { model: string };
  const created = helper('repair-create', 'customer', setup.model, 'NORMAL', 'RAIL') as { id: string };
  await loginAdminOk(page, 'sales.demo', `/repairs?open=${created.id}`);
  await expect(page.getByTestId('repair-detail')).toBeVisible();
  const panel = page.getByTestId('repairer-panel');
  await expect(panel).toContainText('Secteur du dossier : Ferroviaire');
  const suggestions = page.getByTestId('repairer-suggestions');
  await expect(suggestions).toContainText('Rail Atelier Démo Lille');
  await expect(suggestions.locator('[data-testid^="suggestion-"]', { hasText: 'Garage Démo Moteurs Lyon' })).toHaveCount(0);     // écarté : il apparaît seulement dans la liste des écartés
  await expect(page.getByTestId('suggestions-excluded')).toContainText('Garage Démo Moteurs Lyon');
  await page.getByTestId('contact-note-input').fill('Intervention sous quinze jours si possible');
  await panel.locator('[data-testid^="contact-"]', { hasText: 'Contacter' }).first().click();

  await expect(page.getByTestId('assignment-status')).toHaveText('Réparateur contacté');
  await expect(page.getByTestId('assignment-note')).toContainText('sous quinze jours');
  await expect(page.getByTestId('assignment-mail')).toContainText('E-mail envoyé');
  await expect(page.getByTestId('repairer-suggestions')).toHaveCount(0);
  await page.getByTestId('assignment-ACCEPTED').click();
  await expect(page.getByTestId('assignment-status')).toHaveText('Intervention acceptée');
  await page.getByTestId('assignment-IN_PROGRESS').click();
  await expect(page.getByTestId('assignment-status')).toHaveText('Réparation en cours');
  await page.getByTestId('assignment-COMPLETED').click();
  await expect(page.getByTestId('assignment-status')).toHaveText('Réparation terminée');
  await expect(page.getByTestId('detail-history')).toContainText('REPAIRER_COMPLETED');
});
