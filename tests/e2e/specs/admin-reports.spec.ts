/** Rapports du back-office (navigateur réel, pile réelle) : génération, période et fuseau, sources, fichiers vérifiés, téléchargement XLSX, sections indisponibles sans zéro trompeur. */
import { expect, test } from '@playwright/test';
import { loginAdminOk } from '../support.ts';

test.describe('rapports', () => {
  test('un administrateur génère un rapport : période, fuseau, sources, chiffres et fichiers vérifiés', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await page.getByTestId('nav-reports').click();
    await expect(page.getByTestId('page-title')).toHaveText('Rapports');
    await expect(page.getByTestId('report-phase')).toHaveText('Prêt');
    await page.getByTestId('kind-on_demand').click();
    await page.getByTestId('period-30d').click();
    await page.getByTestId('report-generate').click();
    await expect(page.getByTestId('report-view')).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId('report-period')).toContainText('30 derniers jours');
    await expect(page.getByTestId('report-bounds')).toContainText('Europe/Paris');
    await expect(page.getByTestId('report-source').first()).toContainText('GET /v1/orders');
    await expect(page.getByTestId('figure-orders-orders_total')).toBeVisible();
    for (const f of ['json', 'csv', 'md', 'xlsx']) await expect(page.getByTestId(`download-${f}`)).toContainText('vérifié');
    const [dl] = await Promise.all([page.waitForEvent('download'), page.getByTestId('download-xlsx').click()]);
    expect(dl.suggestedFilename()).toMatch(/^rapport-[0-9a-f]{8}\.xlsx$/);
    await expect(page.getByTestId('report-history')).toContainText('Rapport à la demande');
  });

  test('le commercial n\'a pas le droit de lire le stock : la section est déclarée indisponible, pas à zéro', async ({ page }) => {
    await loginAdminOk(page, 'sales.demo');
    await page.getByTestId('nav-reports').click();
    await page.getByTestId('report-generate').click();
    await expect(page.getByTestId('report-view')).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId('report-completeness')).toHaveText('Incomplet');
    await expect(page.getByTestId('report-unavailable')).toContainText('Stock sous seuil');
    await expect(page.getByTestId('report-section-low_stock')).toHaveCount(0);
  });

  test('un rapport est privé : un autre membre du personnel ne le voit pas dans son historique', async ({ page }) => {
    await loginAdminOk(page, 'analyst.demo');
    await page.getByTestId('nav-reports').click();
    await expect(page.getByTestId('report-history')).toBeVisible();
    await expect(page.getByTestId('report-history')).not.toContainText('30 derniers jours');   // le rapport « 30 derniers jours » généré à la demande par l'administrateur reste privé (seuls les rapports d'automatisation sont partagés admin/analyste)
    await expect(page.getByTestId('report-view')).toHaveCount(0);                      // rien n'est ouvert sans action
  });

  test('automatisations : identité de service honnête, exécution manuelle idempotente, invisible pour un commercial', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await page.getByTestId('nav-reports').click();
    await expect(page.getByTestId('automations')).toBeVisible();
    await expect(page.getByTestId('automation-identity')).toContainText(/non configurée|configurée|prête|indisponible/);
    await expect(page.getByTestId('automation-daily_report')).toBeVisible();
    await page.getByTestId('automation-run').click();
    await expect(page.getByTestId('automation-results')).toBeVisible({ timeout: 90_000 });
    await page.getByTestId('automation-run').click();
    await expect(page.getByTestId('automation-results')).toContainText('ignorée (déjà traitée)', { timeout: 90_000 });   // même fenêtre : aucune seconde exécution
  });

  test('un commercial ne voit pas les automatisations', async ({ page }) => {
    await loginAdminOk(page, 'sales.demo');
    await page.getByTestId('nav-reports').click();
    await expect(page.getByTestId('report-form')).toBeVisible();
    await expect(page.getByTestId('automations')).toHaveCount(0);
  });
});
