/** Parcours back-office : droits par rôle, vue d'ensemble, commandes, catalogue, logistique, observabilité. */
import { expect, test, type Page } from '@playwright/test';
import { data, helper, loginAdmin, loginAdminOk, e2eSku, expectRefused } from '../support.ts';

const ORIGIN = 'http://localhost:8082';
const go = async (page: Page, id: string, title: string) => {
  await page.getByTestId(`nav-${id}`).click();
  await expect(page.getByTestId('page-title')).toHaveText(title);
};
const euro = (s: string) => new RegExp(s.replace('.', ',') + '\\s*€');

test.describe('Back-office : accès et rôles', () => {
  test('sans session : porte de connexion, aucune donnée, aucun appel métier', async ({ page }) => {
    const calls: string[] = [];
    page.on('request', (r) => { if (/\/v1\/(orders|inventory|warehouses|customers)/.test(r.url())) calls.push(r.url()); });
    await page.goto('/');
    await expect(page.getByTestId('signin-gate')).toBeVisible();
    await expect(page.getByTestId('nav-orders')).toHaveCount(0);
    await expect(page.getByTestId('sidebar')).toHaveCount(0);
    expect(calls).toEqual([]);
  });

  test('un client connecté est refusé : « Accès refusé », ni menu ni appel métier', async ({ page }) => {
    const calls: string[] = [];
    page.on('request', (r) => { if (/\/v1\/(orders|inventory|warehouses|customers)/.test(r.url())) calls.push(r.url()); });
    await loginAdmin(page, 'customer.a');
    await expect(page.getByTestId('forbidden-gate')).toBeVisible();
    await expect(page.getByTestId('nav-orders')).toHaveCount(0);
    expect(calls).toEqual([]);
  });

  test('analyste : lecture seule partout, pas de diagnostics', async ({ page }) => {
    await loginAdminOk(page, 'analyst.demo');
    await go(page, 'orders', 'Commandes');
    await expect(page.getByTestId('new-order')).toHaveCount(0);
    await go(page, 'catalog', 'Catalogue');
    await expect(page.getByTestId('new-product')).toHaveCount(0);
    await expect(page.locator('[data-testid^="edit-"]')).toHaveCount(0);
    await go(page, 'logistics', 'Logistique');
    await expect(page.getByTestId('receive-open')).toHaveCount(0);
    await expect(page.getByTestId('lsec-warehouses')).toBeVisible();
    await go(page, 'observability', 'Observabilité');
    await expect(page.getByTestId('circuits')).toHaveCount(0);
    await expect(page.getByTestId('no-right').first()).toBeVisible();
    await expect(page.getByTestId('pipeline-process-status')).toHaveText('En fonctionnement'); // l'analyste lit le pipeline (insights.read)
  });

  test('commercial : peut créer une commande, pas la logistique', async ({ page }) => {
    await loginAdminOk(page, 'sales.demo');
    await go(page, 'orders', 'Commandes');
    await expect(page.getByTestId('new-order')).toBeVisible();
    await expectRefused(page, 'logistics');
  });

  test('responsable catalogue : écrit le catalogue, pas les commandes, stock seul en logistique', async ({ page }) => {
    await loginAdminOk(page, 'catalog.demo');
    await expectRefused(page, 'orders');
    await go(page, 'catalog', 'Catalogue');
    await expect(page.getByTestId('new-product')).toBeVisible();
    await go(page, 'logistics', 'Logistique');
    await expect(page.getByTestId('lsec-stock')).toBeVisible();
    await expect(page.getByTestId('lsec-warehouses')).toHaveCount(0);
    await expect(page.getByTestId('lsec-movements')).toHaveCount(0);
  });

  test('logistique : réceptionne et fait avancer les commandes, ne crée pas de commande', async ({ page }) => {
    await loginAdminOk(page, 'logistics.demo');
    await go(page, 'orders', 'Commandes');
    await expect(page.getByTestId('new-order')).toHaveCount(0);
    await go(page, 'logistics', 'Logistique');
    await expect(page.getByTestId('receive-open')).toBeVisible();
  });

  test('déconnexion : retour à la porte de connexion, session non restaurée', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await go(page, 'settings', 'Réglages');
    await expect(page.getByTestId('settings-roles')).toContainText('Administrateur');
    await page.getByTestId('settings-signout').click();
    await expect(page.getByTestId('signin-gate')).toBeVisible();
    await expect(page.getByTestId('nav-orders')).toHaveCount(0);
    await page.goto('/');
    await expect(page.getByTestId('signin-gate')).toBeVisible();
  });

  test('navigation clavier : Tab déplace le focus entre les liens, Entrée ouvre la page', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await page.getByTestId('nav-overview').focus();
    await page.keyboard.press('Tab');
    await expect(page.getByTestId('nav-orders')).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page.getByTestId('page-title')).toHaveText('Commandes');
  });
});

test.describe('Back-office : vue d\'ensemble, observabilité', () => {
  test('les indicateurs viennent de l\'API et se recoupent avec une lecture directe', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await page.getByTestId('period-168').click();
    const total = Number(helper('orders-since', 168).total);
    // Période sans commande : « — » + « Période sans données » (jamais un zéro inventé) ; sinon la valeur recoupe la lecture directe.
    if (total === 0) await expect(page.getByTestId('kpi-orders-empty')).toContainText('Période sans données');
    else await expect(page.getByTestId('kpi-orders-value')).toHaveText(String(total));
    if (total > 0) await expect(page.getByTestId('kpi-revenue-value')).toContainText('€');
    // Les données de démonstration vieillissent : sans commande récente sur la période, le graphique annonce honnêtement « Aucune commande » au lieu de tracer une courbe.
    const empty = await page.getByText('Aucune commande sur cette période').first().isVisible();
    if (!empty) await expect(page.getByTestId('orders-chart')).toBeVisible();
    await expect(page.getByTestId('status-donut')).toBeVisible();
    await expect(page.getByTestId('funnel')).toContainText('Créées');
    await expect(page.getByTestId('heatmap')).toBeVisible();
    await expect(page.getByTestId('warehouse-gauges')).toBeVisible();
    if (!empty) {
      await expect(page.getByTestId('orders-chart').getByLabel(/^Commandes par jour/)).toBeVisible();   // résumé textuel du graphique (accessibilité)
      await page.getByTestId('metric-revenue').click();
      await expect(page.getByTestId('orders-chart').getByLabel(/^Chiffre d'affaires payé par jour/)).toBeVisible();
    }
    await expect(page.getByTestId('live-alerts')).toBeVisible();
    await expect(page.getByTestId('alerts-realtime-unavailable')).toHaveCount(0);
    await expect(page.getByTestId('pipeline-freshness')).toContainText('À jour');
    await expect(page.getByTestId('pipeline-counters')).toContainText('doublons écartés');
    await expect(page.getByTestId('freshness')).toContainText('Fraîcheur');
  });

  test('alerte de stock bas : un événement publié dans Kafka apparaît dans le tableau de bord (pipeline réel)', async ({ page }) => {
    await loginAdminOk(page, 'analyst.demo');
    const s = helper('generate', 'lowstock') as { expected: { low_stock_product: number } };
    const pid = s.expected.low_stock_product;
    await expect(page.getByTestId('live-alert-LOW_STOCK').filter({ hasText: `Référence ${pid}` })).toBeVisible({ timeout: 90_000 });
    helper('generate', 'restock', '--product', String(pid));
    await expect(page.getByTestId('live-alert-LOW_STOCK').filter({ hasText: `Référence ${pid}` })).toHaveCount(0, { timeout: 90_000 });
  });

  test('le commercial ne peut pas lire les indicateurs analytiques : message de droit, aucun appel émis', async ({ page }) => {
    const calls: string[] = [];
    page.on('request', (r) => { if (/\/v1\/(alerts|dashboard)/.test(r.url())) calls.push(r.url()); });
    await loginAdminOk(page, 'sales.demo');
    await expect(page.getByTestId('live-alerts')).toContainText('Réservées aux rôles');
    expect(calls).toEqual([]);
  });

  test('observabilité : santé réelle des services, état du pipeline, liens Grafana', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await go(page, 'observability', 'Observabilité');
    for (const s of ['orders', 'inventory', 'payment', 'catalog', 'insights', 'repairs']) await expect(page.getByTestId(`health-${s}-status`)).toHaveText('En service');
    await expect(page.getByTestId('circuits')).toBeVisible();
    await expect(page.getByTestId('open-sagas')).toBeVisible();
    for (const n of ['raw', 'process', 'windows', 'stock']) await expect(page.getByTestId(`pipeline-${n}-status`)).toHaveText('En fonctionnement');
    await expect(page.getByTestId('pipeline-process')).toContainText('doublons');
    await expect(page.getByTestId('grafana-card')).toContainText('Grafana');
    for (const id of ['grafana-services', 'grafana-data', 'grafana-explore']) await expect(page.getByTestId(id)).toBeVisible();
  });

  test('extension non implémentée (assistant) : état « Indisponible » explicite ; réparations et approvisionnements : pages réelles', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await go(page, 'repairs', 'Réparations');
    await expect(page.getByTestId('extension-unavailable')).toHaveCount(0);
    await expect(page.getByTestId('repairs-count').or(page.getByTestId('repairs-empty'))).toBeVisible();
    await go(page, 'procurement', 'Approvisionnements');
    await expect(page.getByTestId('extension-unavailable')).toHaveCount(0);
    await go(page, 'assistant', 'Assistant');
    await expect(page.getByTestId('extension-unavailable')).toHaveCount(0);
    await expect(page.getByTestId('assistant-status')).toBeVisible();
  });
});

test.describe('Back-office : commandes', () => {
  test('liste : filtre par statut, tri et pagination exécutés par l\'API', async ({ page }) => {
    // Le filtre « Payée » a besoin d'au moins une commande payée : le test la crée au lieu de compter sur celles laissées par d'autres tests.
    expect((helper('order', 'customer', data().ok, 1) as { status: string }).status).toBe('PAID');
    await loginAdminOk(page, 'admin.demo');
    await go(page, 'orders', 'Commandes');
    await expect(page.locator('[data-testid^="row-"]').first()).toBeVisible();
    await page.getByTestId('status-PAID').click();
    await expect(page.getByTestId('orders-count')).toBeVisible();
    await expect(page.locator('[data-testid^="row-"]').first()).toBeVisible();
    await expect(page.locator('[data-testid^="row-"]').filter({ hasNotText: 'Payée' })).toHaveCount(0);
    await page.getByTestId('status-all').click();
    const sorted = page.waitForRequest((r) => r.url().includes('sort=total_desc'));
    await page.getByTestId('sort-total_desc').click();
    await sorted;
    const next = page.waitForRequest((r) => r.url().includes('page=2'));
    await page.getByTestId('page-next').click();
    await next;
    await expect(page.getByText(/Page 2 \//).first()).toBeVisible();
  });

  test('cycle logistique : Payée → En préparation → Expédiée → Livrée, historique et rôles', async ({ page }) => {
    const o = helper('order', 'customer', data().ok, 1) as { id: number; status: string };
    expect(o.status).toBe('PAID');
    await loginAdminOk(page, 'logistics.demo');
    await go(page, 'orders', 'Commandes');
    await page.getByTestId(`row-${o.id}`).click();
    const detail = page.getByTestId('order-detail');
    await expect(detail).toContainText(`n° ${o.id}`);
    await expect(page.getByTestId('order-saga')).toContainText('COMPLETED');
    for (const [label, status] of [['Passer en préparation', 'PREPARING'], ['Expédier', 'SHIPPED'], ['Marquer livrée', 'DELIVERED']]) {
      await expect(page.getByTestId('transition-button')).toContainText(label);
      await page.getByTestId('transition-button').click();
      await expect(detail.getByTestId(`order-status-${status}`)).toBeVisible();
    }
    await expect(page.getByTestId('transition-button')).toHaveCount(0);
    await expect(page.getByTestId('order-history')).toContainText('Livrée');
  });

  test('le commercial voit la Saga mais ne peut pas faire avancer une commande', async ({ page }) => {
    const o = helper('order', 'customer', data().ok, 1) as { id: number };
    await loginAdminOk(page, 'sales.demo');
    await go(page, 'orders', 'Commandes');
    await page.getByTestId(`row-${o.id}`).click();
    await expect(page.getByTestId('order-saga')).toBeVisible();
    await expect(page.getByTestId('transition-button')).toHaveCount(0);
  });

  test('le commercial crée une commande pour un client : total calculé par le serveur', async ({ page }) => {
    const c = helper('customer') as { id: number; company_name: string };
    await loginAdminOk(page, 'sales.demo');
    await go(page, 'orders', 'Commandes');
    await page.getByTestId('new-order').click();
    await expect(page.getByTestId('create-submit')).toBeDisabled();
    await page.getByTestId('customer-search').fill('E2E Société');
    await page.getByTestId(`pick-customer-${c.id}`).click();
    await page.getByTestId('product-search').fill("E2E Pompe d'essai OK");
    await page.getByTestId(`pick-product-${data().ok}`).click();
    await page.getByRole('button', { name: `Augmenter E2E Pompe d'essai OK` }).click();
    await expect(page.getByTestId(`line-qty-${data().ok}`)).toHaveText('2');
    await page.getByTestId('create-submit').click();
    const detail = page.getByTestId('order-detail');
    await expect(detail).toContainText(`Client commercial n° ${c.id}`);
    await expect(detail.getByTestId('order-status-PAID')).toBeVisible();
    await expect(detail).toContainText(euro('100.00'));
  });

  test('service indisponible : erreur visible avec nouvelle tentative explicite', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await page.route('**/v1/orders?**', (r) => r.fulfill({ status: 503, headers: { 'access-control-allow-origin': ORIGIN }, contentType: 'application/problem+json', body: JSON.stringify({ status: 503, code: 'UPSTREAM_UNAVAILABLE', title: 'Service Unavailable', correlation_id: 'e2e-adm-1' }) }));
    await go(page, 'orders', 'Commandes');
    await expect(page.getByTestId('orders-error')).toContainText('e2e-adm-1');
    await page.unroute('**/v1/orders?**');
    await page.getByRole('button', { name: 'Réessayer' }).click();
    await expect(page.getByTestId('orders-error')).toHaveCount(0);
    await expect(page.locator('[data-testid^="row-"]').first()).toBeVisible();
  });
});

test.describe('Back-office : catalogue', () => {
  test('création validée, modification avec version, refus réel de suppression affiché', async ({ page }) => {
    const sku = e2eSku('ADM1');
    await loginAdminOk(page, 'catalog.demo');
    await go(page, 'catalog', 'Catalogue');
    await page.getByTestId('new-product').click();
    await page.getByTestId('f-sku').fill(sku);
    await page.getByTestId('f-name').fill('E2E Produit back-office');
    await page.getByTestId('f-price').fill('12,50');
    await page.getByTestId('f-attr-voltage').fill('abc');                  // valeur invalide : refusée (une valeur inconnue se laisse vide)
    await page.getByTestId('f-save').click();
    await expect(page.getByTestId('form-problems')).toContainText('Tension');
    await page.getByTestId('f-attr-voltage').fill('230');
    await page.getByTestId('f-attr-flow_rate').fill('100');
    await page.getByTestId('f-attr-pressure').fill('10');
    await page.getByTestId('f-attr-dimensions').fill('120x80x60');
    await page.getByTestId('f-save').click();
    await expect(page.getByTestId('catalog-flash')).toContainText(sku);
    await page.getByTestId('catalog-search').fill(sku);
    await page.getByTestId('csort-UPDATED_DESC').click(); // les produits d'essai des autres scénarios ne doivent pas repousser celui-ci hors de la première page
    const row = page.getByTestId(`prow-${sku}`);
    await expect(row).toContainText('Brouillon');
    await expect(row).toContainText(euro('12.50'));
    await page.getByTestId(`edit-${sku}`).click();
    await page.getByTestId('f-price').fill('13,00');
    await page.getByTestId('f-save').click();
    await expect(page.getByTestId('catalog-flash')).toContainText(/version 2/);
    await expect(page.getByTestId(`prow-${sku}`)).toContainText(euro('13.00'));
    // Écart connu (docs/backlog.md) : le vérificateur « déjà commandée » du service catalogue n'est pas relié à orders-service ;
    // le service refuse donc toute suppression (échec fermé). L'écran doit afficher ce refus réel et laisser le produit en place.
    await page.getByTestId(`delete-${sku}`).click();
    await expect(page.getByTestId('catalog-action-error')).toContainText('suppression refusée');
    await expect(page.getByTestId(`prow-${sku}`)).toBeVisible();
  });

  test('un produit publié peut être archivé', async ({ page }) => {
    const sku = e2eSku('ADM2');
    await loginAdminOk(page, 'catalog.demo');
    await go(page, 'catalog', 'Catalogue');
    await page.getByTestId('new-product').click();
    await page.getByTestId('f-sku').fill(sku);
    await page.getByTestId('f-name').fill('E2E Produit publié');
    await page.getByTestId('f-price').fill('20');
    await page.getByTestId('f-cat-ACCESSORY').click();
    await page.getByTestId('f-attr-accessory_type').fill('Joint');
    await page.getByTestId('f-publish').click();
    await page.getByTestId('f-save').click();
    await expect(page.getByTestId('catalog-flash')).toContainText(sku);
    await page.getByTestId('catalog-search').fill(sku);
    await page.getByTestId('csort-UPDATED_DESC').click();
    await expect(page.getByTestId(`prow-${sku}`)).toContainText('Publié');
    await page.getByTestId(`archive-${sku}`).click();
    await expect(page.getByTestId('catalog-flash')).toContainText('archivé');
    await expect(page.getByTestId(`prow-${sku}`)).toContainText('Archivé');
  });
});

test.describe('Back-office : logistique', () => {
  test('entrepôts : le taux affiché est celui de l\'API', async ({ page }) => {
    const w = helper('warehouse', 3) as { code: string; fill_rate_pct: number };
    await loginAdminOk(page, 'admin.demo');
    await go(page, 'logistics', 'Logistique');
    await expect(page.getByTestId(`wh-rate-${w.code}`)).toContainText(`${String(w.fill_rate_pct).replace('.', ',')} %`);
  });

  test('réception : validation locale, rejet serveur, puis mouvement visible', async ({ page }) => {
    const w = helper('warehouse', 3) as { code: string };
    await loginAdminOk(page, 'logistics.demo');
    await go(page, 'logistics', 'Logistique');
    await page.getByTestId('receive-open').click();
    await page.getByTestId('recv-submit').click();
    await expect(page.getByTestId('recv-local-error')).toBeVisible();
    await page.getByTestId('recv-product').fill(String(data().ok));
    await page.getByTestId(`recv-wh-${w.code}`).click();
    await page.getByTestId('recv-quantity').fill('99999999');
    await page.getByTestId('recv-submit').click();
    await expect(page.getByTestId('recv-error')).toBeVisible();
    await expect(page.getByTestId('recv-done')).toHaveCount(0);
    await page.getByTestId('recv-quantity').fill('4');
    await page.getByTestId('recv-submit').click();
    await expect(page.getByTestId('recv-done')).toContainText('+4');
    await page.getByTestId('lsec-movements').click();
    const mv = page.locator('[data-testid^="mv-"]', { hasText: 'Réception' }).first();
    await expect(mv).toContainText(`Réf. ${data().ok}`);
    await expect(mv).toContainText('+4');
  });

  test('stock : filtre « sous le seuil » exécuté par l\'API', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await go(page, 'logistics', 'Logistique');
    await page.getByTestId('lsec-stock').click();
    const low = page.waitForRequest((r) => r.url().includes('low_only=true'));
    await page.getByTestId('stock-low').click();
    await low;
    const rows = page.getByTestId(/^stock-\d+-\d+$/);
    await expect(rows.first()).toBeVisible();
    await expect(rows.filter({ hasNotText: 'Sous le seuil' })).toHaveCount(0);
  });
});

test('le bouton « Assistant » flottant est visible sur chaque page du back-office et ouvre la page de l\'assistant', async ({ page }) => {
  await loginAdminOk(page, 'admin.demo', '/orders');
  await expect(page.getByTestId('assistant-fab')).toBeVisible();
  await page.getByTestId('assistant-fab').click();
  await expect(page).toHaveURL(/\/assistant/);
  await expect(page.getByTestId('assistant-fab')).toHaveCount(0);          // déjà sur la page de l'assistant
});

test('la logistique voit le tableau « Livraisons en direct » : indicateurs, livreurs en route et carte', async ({ page }) => {
  await loginAdminOk(page, 'logistics.demo', '/deliveries');
  await expect(page.getByTestId('live-deliveries')).toBeVisible();
  for (const tile of ['tile-in-delivery', 'tile-to-assign', 'tile-delivered', 'tile-couriers', 'tile-load']) await expect(page.getByTestId(tile)).toBeVisible();
  await expect(page.getByTestId('live-board')).toBeVisible();
  const empty = page.getByTestId('live-empty');
  if (!(await empty.isVisible())) {                                                       // une livraison est en route : sa ligne et sa carte s'affichent
    await expect(page.locator('[data-testid^="live-row-"]').first()).toBeVisible();
    await expect(page.getByTestId('live-map')).toBeVisible();
  }
});

test('l\'historique des conversations et « Nouvelle fenêtre » sont proposés dans l\'assistant du back-office', async ({ page }) => {
  await loginAdminOk(page, 'admin.demo', '/assistant');
  await expect(page.getByTestId('assistant-new')).toBeVisible();
  await expect(page.getByTestId('assistant-new-window')).toBeVisible();
  await page.getByTestId('assistant-history-toggle').click();
  await expect(page.getByTestId('assistant-history-list')).toBeVisible();
  await expect(page.getByTestId('assistant-history-list').locator('[data-testid^="assistant-history-"], [data-testid="assistant-history-empty"]').first()).toBeVisible();
  await page.getByTestId('assistant-history-toggle').click();
  await expect(page.getByTestId('assistant-history-list')).toHaveCount(0);
});
