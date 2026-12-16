/**
 * Centre d'alertes du back-office (ADR-033) dans un vrai navigateur et la vraie pile : la CONDITION (décidée par le moteur) et le TRAITEMENT (décidé par l'équipe) restent distincts ;
 * acquitter, affecter, commenter et différer sont tracés ; la dérogation de l'administration ne masque pas une condition active ; l'analyse lit sans agir ; abonnements d'équipe.
 * Le moteur de la règle est joué par les mêmes instructions SQL que le pipeline (helper alert-raise / alert-resolve).
 */
import { test, expect, type Page } from '@playwright/test';
import { helper, loginAdminOk } from '../support.ts';

const raise = (severity = 'WARNING', type = 'LOW_STOCK') => helper('alert-raise', severity, type) as { key: string; incident: number };

async function openIncident(page: Page, incident: number) {
  // On attend l'un OU l'autre : `isVisible()` seul répond tout de suite, avant la fin de l'affichage, et cherchait à tort le bouton de filtres sur un grand écran.
  await expect(page.getByTestId('alert-search').or(page.getByTestId('filters-toggle'))).toBeVisible();
  if (!(await page.getByTestId('alert-search').isVisible())) await page.getByTestId('filters-toggle').click();   // téléphone : filtres repliés
  await page.getByTestId('alert-search').fill(`ALERT-${incident}`);
  await page.getByTestId(`alert-row-${incident}`).click();
  await expect(page.getByTestId('alert-detail')).toBeVisible();
}

async function toAlerts(page: Page) {
  await page.getByTestId('topbar-alerts').click().catch(async () => { await page.getByTestId('burger').click(); await page.getByTestId('drawer-nav-alerts').click(); });
  await expect(page.getByTestId('page-title')).toHaveText('Alertes');
}

test('la logistique traite une alerte de stock : acquitter ne répare rien, affecter, commenter, différer ; la résolution du moteur conserve tout', async ({ page }) => {
  const a = raise('CRITICAL');
  await loginAdminOk(page, 'logistics.demo', '/alerts');
  await expect(page.getByTestId('page-title')).toHaveText('Alertes');
  await expect(page.getByTestId('alert-counters')).toContainText('Non acquittées');
  await openIncident(page, a.incident);
  await expect(page.getByTestId('alert-condition')).toHaveText('Condition active');
  await expect(page.getByTestId('alert-handling')).toHaveText('Non acquittée');
  await page.getByTestId('alert-ack').click();
  await expect(page.getByTestId('alert-handling')).toHaveText('Acquittée');
  await expect(page.getByTestId('alert-condition')).toHaveText('Condition active');                   // acquitter ne répare rien
  await page.getByTestId('alert-assignee').fill('Louis');
  await page.getByTestId('alert-team-logistics').click();
  await page.getByTestId('alert-assign').click();
  await expect(page.getByTestId('alert-owner')).toContainText('Louis');
  await expect(page.getByTestId('alert-owner')).toContainText('Logistique');
  await page.getByTestId('alert-comment').fill('Réception fournisseur prévue demain matin');
  await page.getByTestId('alert-comment-send').click();
  await expect(page.getByTestId('alert-history')).toContainText('Réception fournisseur prévue demain matin');
  await page.getByTestId('alert-defer-4').click();
  await expect(page.getByTestId('alert-defer')).toBeDisabled();                                       // le motif est obligatoire
  await page.getByTestId('alert-defer-reason').fill('attente de la livraison');
  await page.getByTestId('alert-defer').click();
  await expect(page.getByTestId('alert-handling')).toHaveText('Différée');
  await expect(page.getByTestId('alert-open-related')).toContainText('stock');                          // lien vers l'objet concerné
  await expect(page.getByTestId('alert-dismiss')).toHaveCount(0);                                     // la dérogation n'est pas offerte à la logistique
  // le moteur constate que la condition a disparu : l'incident est résolu, l'historique reste
  helper('alert-resolve', a.key);
  await page.reload();
  await page.getByTestId('alert-state-resolved').click();
  await openIncident(page, a.incident);
  await expect(page.getByTestId('alert-condition')).toHaveText('Condition résolue');
  await expect(page.getByTestId('alert-history')).toContainText('Acquittée');
  await expect(page.getByTestId('alert-history')).toContainText('Condition résolue par le moteur');
  await expect(page.getByTestId('alert-ack')).toHaveCount(0);                                         // plus rien à traiter
  await expect(page.getByTestId('alert-notifications')).toBeVisible();
});

test('l\'administration écarte une alerte dont la condition est active : elle reste visible, marquée, avec son motif ; abonnement d\'équipe créé depuis l\'écran', async ({ page }) => {
  const a = raise('WARNING', 'PAYMENT_FAILURE');
  await loginAdminOk(page, 'admin.demo', '/alerts');
  await openIncident(page, a.incident);
  await page.getByTestId('alert-dismiss-reason').fill('suivi assuré par le service de paiement');
  await page.getByTestId('alert-dismiss').click();
  await expect(page.getByTestId('alert-dismissed')).toContainText('condition est active');
  await expect(page.getByTestId('alert-condition')).toHaveText('Condition active');
  await expect(page.getByTestId('alert-dismissed-note')).toContainText('suivi assuré par le service de paiement');
  await page.getByTestId('alert-detail-close').click();
  await expect(page.getByTestId(`alert-row-${a.incident}`)).toBeVisible();                            // une fermeture manuelle ne masque pas la condition
  await expect(page.getByTestId('counter-dismissed_while_active')).not.toHaveText('0');
  // abonnement : adresse validée, équipe, types, sévérité
  const email = `tst-${Date.now().toString(36)}@reloop.example`;
  await page.getByTestId('subscription-email').fill('pas-une-adresse');
  await page.getByTestId('subscription-add').click();
  await expect(page.getByTestId('subscription-error')).toBeVisible();                                   // refusée par le serveur
  await page.getByTestId('subscription-email').fill(email);
  await page.getByTestId('subscription-type-LOW_STOCK').click();
  await page.getByTestId('subscription-remind').fill('30');
  await page.getByTestId('subscription-add').click();
  await expect(page.getByTestId('alert-subscriptions')).toContainText(email);
  await expect(page.getByTestId('alert-subscriptions')).toContainText('Stock bas');
  await expect(page.getByTestId('alert-subscriptions')).toContainText('rappel 30 min');
});

test('droits : l\'analyste lit sans agir, la logistique ne voit pas les paiements, le commercial n\'a pas le centre d\'alertes', async ({ page, browser }) => {
  const stock = raise('WARNING');
  const pay = raise('CRITICAL', 'PAYMENT_FAILURE');
  await loginAdminOk(page, 'analyst.demo', '/alerts');
  await openIncident(page, stock.incident);
  await expect(page.getByTestId('alert-readonly')).toBeVisible();
  await expect(page.getByTestId('alert-actions')).toHaveCount(0);
  await expect(page.getByTestId('alert-notifications')).toHaveCount(0);                               // ni adresses ni état d'envoi pour l'analyse
  await expect(page.getByTestId('alert-subscriptions')).toHaveCount(0);
  const ctx = await browser.newContext({ baseURL: 'http://localhost:8082' });
  const logi = await ctx.newPage();
  await loginAdminOk(logi, 'logistics.demo', '/alerts');
  await logi.getByTestId('alert-search').fill(`ALERT-${pay.incident}`);
  await expect(logi.getByTestId(`alert-row-${pay.incident}`)).toHaveCount(0);                         // type hors de son périmètre
  await expect(logi.getByTestId('alert-subscriptions')).toHaveCount(0);
  const sales = await browser.newContext({ baseURL: 'http://localhost:8082' });
  const s = await sales.newPage();
  await loginAdminOk(s, 'sales.demo', '/alerts');
  await expect(s.getByTestId('no-right')).toBeVisible();
  await ctx.close(); await sales.close();
});

test('téléphone : le centre d\'alertes reste utilisable sans débordement', async ({ browser }) => {
  const a = raise('WARNING');
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, baseURL: 'http://localhost:8082' });
  const p = await ctx.newPage();
  await loginAdminOk(p, 'logistics.demo', '/alerts');
  await openIncident(p, a.incident);
  expect(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await expect(p.getByTestId('alert-ack')).toBeVisible();
  await ctx.close();
});

test("« panier abandonné » (ADR-039) : l'administration voit le type, aucun lien d'objet inventé, acquitter ne répare rien ; la logistique ne le voit pas", async ({ page, browser }) => {
  test.setTimeout(150_000);                                                                          // la levée attend le passage du moteur (jusqu'à 75 s, voir helper.py)
  const a = raise('WARNING', 'CART_ABANDONED');
  await loginAdminOk(page, 'admin.demo', '/alerts');
  await expect(page.getByTestId('page-title')).toHaveText('Alertes');
  await openIncident(page, a.incident);
  await expect(page.getByTestId('alert-detail-title')).toContainText('Panier abandonné');
  await expect(page.getByTestId('alert-open-related')).toHaveCount(0);                                // le sujet est un pseudonyme : aucun lien inventé
  await page.getByTestId('alert-ack').click();
  await expect(page.getByTestId('alert-handling')).toHaveText('Acquittée');
  await expect(page.getByTestId('alert-condition')).toHaveText('Condition active');
  await page.screenshot({ path: 'test-results/panier-abandonne/alerte.png', fullPage: true });
  const other = await (await browser.newContext()).newPage();                                          // la logistique : ce type n'existe pas pour elle
  await loginAdminOk(other, 'logistics.demo', '/alerts');
  await other.getByTestId('alert-search').or(other.getByTestId('filters-toggle')).first().waitFor();
  await expect(other.getByTestId(`alert-row-${a.incident}`)).toHaveCount(0);
  helper('alert-resolve', a.key);
});
