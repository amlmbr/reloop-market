/** Assistant (A6) et brouillons d'achat (A9) dans le back-office : état honnête des fournisseurs, droits, workflow d'approbation.
 * Le modèle local réel est NON déterministe : le scénario qui en dépend est ignoré explicitement s'il n'est pas prêt ; le reste ne dépend d'aucun modèle. */
import { expect, test } from '@playwright/test';
import { loginAdminOk } from '../support.ts';

test.describe('Assistant : état et droits', () => {
  test("l'état des fournisseurs est affiché sans mentir : Azure non configuré tant qu'aucun accès n'est fourni", async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await page.getByTestId('nav-assistant').click();
    await expect(page.getByTestId('page-title')).toHaveText('Assistant');
    await expect(page.getByTestId('assistant-status')).toBeVisible();
    await expect(page.getByTestId('badge-azure')).toContainText(/non configuré|non vérifié/);
    await expect(page.getByTestId('badge-azure')).not.toContainText(/prêt$/);
    await expect(page.getByTestId('badge-local')).toContainText(/Llama local/);
    await expect(page.getByTestId('assistant-disclaimer')).toBeVisible();
  });

  test('un message vide ne part pas : le bouton reste désactivé', async ({ page }) => {
    await loginAdminOk(page, 'analyst.demo');
    await page.getByTestId('nav-assistant').click();
    await expect(page.getByTestId('assistant-send')).toBeDisabled();
    await page.getByTestId('assistant-input').fill('   ');
    await expect(page.getByTestId('assistant-send')).toBeDisabled();
  });
});

test.describe('Assistant : avec le vrai modèle local', () => {
  test("une question sur les commandes est répondue à partir de l'API, avec fournisseur, sources et étapes", async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await page.getByTestId('nav-assistant').click();
    await expect(page.getByTestId('badge-local')).toBeVisible();
    if (!(await page.getByTestId('badge-local').textContent())?.includes('prêt')) test.skip(true, 'Llama local non prêt');
    await page.getByTestId('assistant-input').fill("Combien de commandes ont échoué aujourd'hui ?");           // question analytique : répondue par le modèle à partir de l'API ; « Affiche… » est désormais une navigation (admin-assistant-navigation.spec.ts)
    await page.getByTestId('assistant-send').click();
    await expect(page.getByTestId('msg-provider')).toContainText('Llama local', { timeout: 120_000 });
    await expect(page.getByTestId('msg-text')).not.toHaveText('—');
    await expect(page.getByTestId('source-api').first()).toContainText('GET /v1/orders');
    await page.getByTestId('toggle-steps').click();
    await expect(page.getByTestId('step').first()).toBeVisible();
  });
});

test.describe("Approvisionnements : brouillons d'achat (A9)", () => {
  test('lien profond : le budget est prérempli, un rôle sans droit de préparer ne voit pas le bouton', async ({ page }) => {
    await loginAdminOk(page, 'analyst.demo');
    await page.goto('/procurement?budget=2500');
    await expect(page.getByTestId('budget-input')).toHaveValue('2500');
    await expect(page.getByTestId('purchase-proposals')).toBeVisible();
    await expect(page.getByTestId('proposal-create')).toHaveCount(0);
  });

  test("cycle complet : le commercial prépare et soumet (sans pouvoir approuver) ; un administrateur approuve puis exécute en simulation", async ({ browser }) => {
    const ctx1 = await browser.newContext({ baseURL: 'http://localhost:8082' });
    const sales = await ctx1.newPage();
    await loginAdminOk(sales, 'sales.demo');
    await sales.goto('/procurement?budget=5000');
    await expect(sales.getByTestId('proposal-create')).toBeEnabled({ timeout: 30_000 });
    await sales.getByTestId('proposal-create').click();
    await expect(sales.getByTestId('proposal-detail')).toBeVisible();
    await expect(sales.getByTestId('proposal-simulated')).toContainText('Fournisseur simulé');
    await expect(sales.getByTestId('proposal-status')).toContainText('Brouillon');
    await expect(sales.getByTestId('proposal-approve')).toHaveCount(0);
    await sales.getByTestId('proposal-submit').click();
    await expect(sales.getByTestId('proposal-status')).toContainText("En attente d'approbation");
    await ctx1.close();

    const ctx2 = await browser.newContext({ baseURL: 'http://localhost:8082' });
    const admin = await ctx2.newPage();
    await loginAdminOk(admin, 'admin.demo');
    await admin.goto('/procurement');
    await admin.getByTestId('proposal-open').first().click();
    await expect(admin.getByTestId('proposal-status')).toContainText("En attente d'approbation");
    await admin.getByTestId('proposal-approve').click();
    await expect(admin.getByTestId('proposal-status')).toContainText('Approuvé');
    await admin.getByTestId('proposal-execute').click();
    await expect(admin.getByTestId('proposal-status')).toContainText('Exécuté (simulé)');
    await expect(admin.getByTestId('proposal-notice')).toContainText('aucun fournisseur réel');
    await ctx2.close();
  });

  test('plan multi-pièces (A5) : la bascule est annoncée, le plan est recalculé et ne change pas les brouillons', async ({ page }) => {
    await loginAdminOk(page, 'analyst.demo');
    await page.goto('/procurement?budget=2500');
    await expect(page.getByTestId('plan-unblocked')).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId('plan-multi-note')).toHaveCount(0);
    await page.getByTestId('plan-multi').click();
    await expect(page.getByTestId('plan-multi-note')).toContainText("toutes ses pièces");
    await expect(page.getByTestId('plan-unblocked')).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId('plan-hypotheses')).toContainText('complémentaires');
  });
});
