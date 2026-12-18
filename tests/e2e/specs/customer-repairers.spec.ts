/**
 * Réparateurs partenaires côté boutique (ADR-044) : la fiche produit propose de faire réparer (réparateurs du domaine, disponibles), la demande s'ouvre préremplie avec le secteur,
 * et le client suit l'intervention de SON dossier (contact visible seulement après l'acceptation). Un visiteur voit l'offre sans liste.
 */
import { expect, test } from '@playwright/test';
import { helper, login } from '../support.ts';

test('un visiteur voit l\'offre de réparation sur une fiche produit, sans liste de réparateurs', async ({ page }) => {
  await page.goto('/');
  await page.getByTestId('tab-catalog').click();
  await page.getByTestId(/^product-\d+$/).first().click();
  await expect(page.getByTestId('repairers-block')).toBeVisible();
  await expect(page.getByTestId('repairers-guest')).toContainText('Connectez-vous');
  await expect(page.getByTestId('repairers-ask')).toHaveCount(0);
});

test('un client connecté voit les réparateurs du domaine et ouvre une demande préremplie', async ({ page }) => {
  await login(page);
  await page.getByTestId('tab-catalog').click();
  await page.getByTestId(/^product-\d+$/).first().click();
  await expect(page.getByTestId('repairers-block')).toBeVisible();
  await expect(page.getByTestId('repairers-count')).toContainText(/réparateur|Aucun/);
  await page.getByTestId('repairers-ask').click();
  await expect(page.getByTestId('rf-sector')).toBeVisible();
  await expect(page).toHaveURL(/sector=[A-Z_]+/);                 // le secteur du produit est transmis à la demande
});

test('le client suit l\'intervention du réparateur sur son dossier : contact visible après acceptation', async ({ page }) => {
  const setup = helper('repairs-setup') as unknown as { model: string };
  const created = helper('repair-create', 'customer', setup.model, 'NORMAL', 'RAIL') as { id: string };
  const staff = helper('repair-assign', created.id, 'CONTACTED') as { name: string };
  await login(page);
  await page.goto(`/repairs/${created.id}`);
  await expect(page.getByTestId('repair-assignment')).toContainText('Réparateur partenaire');
  await expect(page.getByTestId('repair-assignment-name')).toContainText(staff.name);
  await expect(page.getByTestId('repair-assignment-status')).toHaveText('Réparateur contacté');
  await expect(page.getByTestId('repair-assignment-contact')).toHaveCount(0);
  helper('repair-assign', created.id, 'ACCEPTED');
  await page.reload();
  await expect(page.getByTestId('repair-assignment-status')).toHaveText('Intervention acceptée');
  await expect(page.getByTestId('repair-assignment-contact')).toBeVisible();
  await expect(page.getByTestId('repair-history')).toContainText('Le réparateur accepte l\'intervention');
});

test('la demande de réparation propose tous les secteurs : modèles filtrés par secteur, icône du secteur, saisie libre', async ({ page }) => {
  await login(page);
  await page.goto('/repairs');
  await expect(page.getByTestId('rf-sector')).toBeVisible();
  await page.getByTestId('rf-sector-AUTOMOTIVE').click();
  await expect(page.getByRole('radio', { name: /Modèle Berline H-Drive 4/ })).toBeVisible();
  await expect(page.getByRole('radio', { name: /Modèle Barista Duo/ })).toHaveCount(0);        // une machine à café n'est pas proposée pour l'automobile
  await page.getByTestId('rf-sector-AERONAUTICS').click();
  await expect(page.getByRole('radio', { name: /Modèle BizJet Light L2/ })).toBeVisible();
  await expect(page.getByRole('radio', { name: /Modèle Berline H-Drive 4/ })).toHaveCount(0);
  await expect(page.getByTestId('equipment-icon').first()).toBeVisible();                       // icône du secteur, pas la photo d'une machine à café
  await page.getByTestId('rf-sector-RAIL').click();
  await expect(page.getByTestId('models-empty')).toContainText('décrivez votre équipement');     // secteur sans modèle documenté : saisie libre
  await page.getByTestId('rf-free-model').fill('Locomotive de manœuvre BB-100');
  await page.getByTestId('rf-next').click();
  await expect(page.getByTestId('rf-title-2')).toBeVisible();                                    // l'étape suivante accepte l'équipement saisi
});
