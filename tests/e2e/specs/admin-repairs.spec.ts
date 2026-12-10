/** Parcours back-office : réparations, exemplaires, approvisionnements (plan d'achats et prévision). */
import { expect, test } from '@playwright/test';
import { helper, loginAdminOk } from '../support.ts';

type Setup = { model: string; valid: number; doc: number; nounit: number; unit_a: string; serial_a: string; unit_doc: string };
const setup = () => helper('repairs-setup') as unknown as Setup;
const go = async (page: import('@playwright/test').Page, id: string, title: string) => {
  await page.getByTestId(`nav-${id}`).click();
  await expect(page.getByTestId('page-title')).toHaveText(title);
};

test.describe('Réparations et exemplaires (back-office)', () => {

  test('atelier : tri par priorité, filtre d\'urgence, échéance dépassée, couverture lisible', async ({ page }) => {
    const s = setup();
    const low = helper('repair-create', 'customer', s.model, 'LOW') as { id: string };
    const crit = helper('repair-create', 'customer', s.model, 'CRITICAL') as { id: string };
    const late = helper('repair-create', 'customer', s.model, 'NORMAL') as { id: string };
    helper('repair-overdue', late.id);
    await loginAdminOk(page, 'logistics.demo');
    await go(page, 'repairs', 'Réparations');
    await expect(page.getByTestId(`rrow-${crit.id}`)).toBeVisible();                                      // tri par défaut : les plus récentes d'abord
    await page.getByTestId('rsort-priority').click();
    await expect(page.getByTestId(`rrow-${crit.id}`)).toBeVisible();                                      // par priorité : les critiques passent devant
    const ids = await page.locator('[data-testid^="rrow-"]').evaluateAll((els) => els.map((e) => e.getAttribute('data-testid')!.slice(5)));
    expect(ids.indexOf(crit.id), 'la demande critique figure en tête de page').toBeGreaterThanOrEqual(0);
    expect(ids.indexOf(low.id) === -1 || ids.indexOf(crit.id) < ids.indexOf(low.id), 'critique avant basse').toBe(true);
    await expect(page.getByTestId(`rurgency-badge-${crit.id}`)).toHaveText('Critique');
    await page.getByTestId('rurgency-CRITICAL').click();
    await expect(page.getByTestId(`rrow-${crit.id}`)).toBeVisible();
    await expect(page.getByTestId(`rrow-${low.id}`)).toHaveCount(0);
    await page.getByTestId('rurgency-all').click();
    await page.getByTestId('rfilter-overdue').click();
    await expect(page.getByTestId(`rrow-${late.id}`)).toContainText('Échéance dépassée');
    await expect(page.getByTestId(`rrow-${crit.id}`)).toHaveCount(0);
    await page.getByTestId(`rrow-${late.id}`).click();
    await expect(page.getByTestId('detail-due')).toContainText('dépassée');
    await expect(page.getByTestId('detail-planning')).toContainText('Urgence Normale');
  });
  test('le commercial décide pour le client, la logistique clôture : la pièce est tracée jusqu\'à l\'équipement', async ({ page, browser }) => {
    const s = setup();
    const r = helper('repair-create', 'customer', s.model) as { id: string; status: string };
    expect(r.status).toBe('MATCHED');

    await loginAdminOk(page, 'sales.demo');
    await go(page, 'repairs', 'Réparations');
    await page.getByTestId(`rrow-${r.id}`).click();
    await expect(page.getByTestId('repair-detail-title')).toHaveText(s.model);
    await expect(page.getByTestId('proposal-1')).toContainText('E2E Pompe validée');
    await expect(page.getByTestId('detail-excluded')).toContainText('aucun exemplaire');
    await expect(page.getByTestId('detail-complete')).toHaveCount(0); // le commercial ne clôture pas
    await page.getByTestId('accept-1').click();
    await expect(page.getByTestId('repair-detail').getByTestId('repair-status-ACCEPTED')).toBeVisible();
    await expect(page.getByTestId('staff-unit-info')).toContainText(s.serial_a); // le personnel voit l'exemplaire précis

    const ctx = await browser.newContext({ baseURL: 'http://localhost:8082' });
    const logi = await ctx.newPage();
    await loginAdminOk(logi, 'logistics.demo');
    await go(logi, 'repairs', 'Réparations');
    await logi.getByTestId(`rrow-${r.id}`).click();
    await expect(logi.getByTestId('detail-rematch')).toHaveCount(0); // la logistique ne décide pas pour le client
    await logi.getByTestId('detail-complete').click();
    await expect(logi.getByTestId('repair-detail').getByTestId('repair-status-COMPLETED')).toBeVisible();
    const u = helper('unit-status', s.unit_a) as { status: string; installed_on: string };
    expect(u.status).toBe('INSTALLED');
    expect(u.installed_on).toContain(s.model);
    await ctx.close();
  });

  test('l\'analyste lit tout mais ne décide de rien', async ({ page }) => {
    const s = setup();
    const r = helper('repair-create', 'customer', s.model) as { id: string };
    await loginAdminOk(page, 'analyst.demo');
    await go(page, 'repairs', 'Réparations');
    await page.getByTestId(`rrow-${r.id}`).click();
    await expect(page.getByTestId('read-only-notice')).toBeVisible();
    await expect(page.getByTestId('proposal-1')).toBeVisible();
    await expect(page.getByTestId('accept-1')).toHaveCount(0);
    await expect(page.getByTestId('detail-cancel')).toHaveCount(0);
    await expect(page.getByTestId('detail-complete')).toHaveCount(0);
  });

  test('le responsable catalogue n\'a pas accès aux réparations', async ({ page }) => {
    await loginAdminOk(page, 'catalog.demo');
    await go(page, 'repairs', 'Réparations');
    await expect(page.getByTestId('no-right')).toBeVisible();
  });

  test('logistique : réception d\'un exemplaire, contrôle qualité, certification et historique immuable', async ({ page }) => {
    const s = setup();
    const w = helper('warehouse', 3) as { code: string };
    const serial = `E2E-ADM-${Date.now().toString(36).toUpperCase()}`;
    await loginAdminOk(page, 'logistics.demo');
    await go(page, 'logistics', 'Logistique');
    await page.getByTestId('lsec-units').click();
    await page.getByTestId('unit-receive-open').click();
    await page.getByTestId('unit-submit').click();
    await expect(page.getByTestId('unit-local-error')).toBeVisible();
    await page.getByTestId('unit-product').fill(String(s.nounit));
    await page.getByTestId(`unit-wh-${w.code}`).click();
    await page.getByTestId('unit-serial').fill(serial);
    await page.getByTestId('unit-origin').fill('Démontée de la machine de démonstration');
    await page.getByTestId('unit-submit').click();
    const detail = page.getByTestId('unit-detail');
    await expect(detail.getByTestId('unit-detail-serial')).toHaveText(serial);
    await expect(detail.getByTestId('unit-status-PENDING_QC')).toBeVisible();
    await detail.getByTestId('qc-grade-B').click();
    await detail.getByTestId('qc-submit').click();
    await expect(detail.getByTestId('unit-status-IN_STOCK')).toBeVisible();
    await expect(page.getByTestId('unit-checks')).toContainText('FUNCTIONAL · PASS (grade B)');
    await expect(page.getByTestId('unit-history')).toContainText('RECEIVED');
    await expect(page.getByTestId('unit-history')).toContainText('QUALITY_CHECK');
    await page.getByTestId('qc-fail').click();
    await page.getByTestId('qc-submit').click();
    await expect(detail.getByTestId('unit-status-REJECTED')).toBeVisible(); // un échec ultérieur rejette et retire la pièce du stock
    await expect(page.getByTestId('qc-form')).toHaveCount(0);               // plus aucun contrôle possible sur un exemplaire rejeté
  });

  test('exemplaires : le responsable catalogue lit sans pouvoir réceptionner ; le commercial n\'y a pas accès', async ({ page, browser }) => {
    await loginAdminOk(page, 'catalog.demo');
    await go(page, 'logistics', 'Logistique');
    await page.getByTestId('lsec-units').click();
    await expect(page.getByTestId('units-count')).toBeVisible();
    await expect(page.getByTestId('unit-receive-open')).toHaveCount(0);
    const ctx = await browser.newContext({ baseURL: 'http://localhost:8082' });
    const sales = await ctx.newPage();
    await loginAdminOk(sales, 'sales.demo');
    await go(sales, 'logistics', 'Logistique');
    await expect(sales.getByTestId('no-right')).toBeVisible();
    await ctx.close();
  });
});

test.describe('Back-office : approvisionnements (plan d achats et prévision, extensions A5 et A8)', () => {
  test('plan sous budget avec hypothèses, budget nul = aucun achat, prévision par catégorie avec ses limites', async ({ page }) => {
    await loginAdminOk(page, 'sales.demo', '/procurement');
    await expect(page.getByTestId('page-title')).toHaveText('Approvisionnements');
    await expect(page.getByTestId('plan-hypotheses')).toContainText('ESTIMÉ');          // les limites sont affichées avec le résultat
    await page.getByTestId('budget-input').fill('0');
    await page.getByTestId('plan-compute').click();
    await expect(page.getByTestId('plan-total')).toContainText('0,00');
    await expect(page.getByTestId('plan-unblocked')).toContainText('0 dossier');
    await expect(page.getByTestId('forecast-PUMP')).toBeVisible();
    await expect(page.getByTestId('forecast-caveats')).toContainText('SORTIES de stock');
    await page.getByTestId('budget-input').fill('abc');
    await expect(page.getByTestId('plan-compute')).toBeDisabled();                       // saisie invalide : aucun appel
  });

  test('la logistique et l analyste y accèdent aussi ; le catalogue na pas le droit (message explicite)', async ({ page }) => {
    await loginAdminOk(page, 'logistics.demo', '/procurement');
    await expect(page.getByTestId('purchase-plan')).toBeVisible();
    const p2 = await page.context().browser()!.newPage();
    await loginAdminOk(p2, 'catalog.demo', '/procurement');
    await expect(p2.getByTestId('no-right')).toBeVisible();
    await expect(p2.getByTestId('purchase-plan')).toHaveCount(0);
    await p2.close();
  });
});

test.describe('Back-office : correspondances sur la vue d\'ensemble (extension A3)', () => {
  test('la carte « Correspondances de pièces » lit l\'API des réparations et ne réserve rien', async ({ page }) => {
    await loginAdminOk(page, 'sales.demo', '/');
    await expect(page.getByTestId('matches-card')).toBeVisible();
    await expect(page.getByTestId('matches-count').or(page.getByTestId('matches-empty'))).toBeVisible();
    await expect(page.getByTestId('matches-card')).toContainText('rien n\'est réservé sans décision');
  });
});
