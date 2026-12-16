/**
 * Boutique : « Mon espace », tableau de bord PERSONNEL du client connecté. Vrai navigateur, vraie passerelle, vrais services, compte de démonstration `customer.a`.
 * Ce que ces scénarios établissent : les blocs viennent des réponses réelles des API (comparées carte à carte), chargement / absence de données / indisponibilité sont distincts,
 * aucun indicateur interne n'est demandé, l'accès rapide fonctionne au clavier et le téléphone ne rogne rien. Les états « vide » et « erreur » sont simulés au niveau du réseau du navigateur
 * (seule la réponse est remplacée) : ils vérifient l'affichage, pas les services.
 */
import { test, expect, type Page } from '@playwright/test';
import { clickTab, clippedElements, login } from '../support.ts';

type Order = { id: number; status: string; ticket_number?: string | null };
const FINISHED = ['DELIVERED', 'CANCELLED', 'PAYMENT_FAILED', 'COMPENSATED'];

async function openDashboard(page: Page) {
  await login(page, 'customer.a', 'tab-dashboard', 'dashboard-user');
  await expect(page.getByRole('heading', { name: 'Mon espace' }).first()).toBeVisible();
}

test('Mon espace : chaque bloc reflète les réponses réelles de l\'API du client connecté, sans donnée interne', async ({ page }) => {
  const requested: string[] = [];
  page.on('request', (r) => { if (r.url().includes('/v1/')) requested.push(new URL(r.url()).pathname); });
  const ordersAnswer = page.waitForResponse((r) => /\/v1\/orders\?/.test(r.url()) && r.request().method() === 'GET' && r.status() === 200);
  await openDashboard(page);
  const orders = (await (await ordersAnswer).json()) as { items: Order[]; total: number };
  await expect(page.getByTestId('dashboard-user')).toContainText('customer.a');
  for (const block of ['dashboard-todo', 'dashboard-orders-progress', 'dashboard-deliveries', 'dashboard-orders-latest', 'dashboard-repairs', 'dashboard-quick']) {
    await expect(page.getByTestId(block)).toBeVisible();
  }
  const progress = orders.items.filter((o) => !FINISHED.includes(o.status)).slice(0, 4).map((o) => o.id);
  const latest = orders.items.slice(0, 3).map((o) => o.id);
  const deliveries = orders.items.filter((o) => o.ticket_number && ['PAID', 'PREPARING', 'SHIPPED', 'DELIVERED'].includes(o.status)).slice(0, 4).map((o) => o.id);
  if (progress.length) { for (const id of progress) await expect(page.getByTestId(`dashboard-order-${id}`)).toBeVisible(); } else { await expect(page.getByTestId('dashboard-orders-progress-empty')).toBeVisible(); }
  if (deliveries.length) { for (const id of deliveries) await expect(page.getByTestId(`dashboard-delivery-${id}`)).toBeVisible(); } else { await expect(page.getByTestId('dashboard-deliveries-empty')).toBeVisible(); }
  if (latest.length) { for (const id of latest) await expect(page.getByTestId(`dashboard-latest-${id}`)).toBeVisible(); } else { await expect(page.getByTestId('dashboard-latest-empty')).toBeVisible(); }
  await expect(page.locator('[data-testid^="dashboard-latest-"]:not([data-testid$="empty"]):not([data-testid$="unavailable"])')).toHaveCount(latest.length);   // ni plus, ni moins que l'API
  await expect(page.locator('[data-testid^="dashboard-order-"]')).toHaveCount(progress.length);
  // aucun indicateur interne de l'atelier, aucune route réservée au personnel
  expect(requested.filter((p) => /\/v1\/(alerts|alert-incidents|dashboard|inventory|reports|couriers|deliveries)\b/.test(p))).toEqual([]);
  const text = await page.getByTestId('dashboard').innerText();
  for (const internal of ['marge', 'alerte', 'stock bas', 'saturation', 'entrepôt']) expect(text.toLowerCase()).not.toContain(internal);
  await page.screenshot({ path: 'test-results/dashboard/1-bureau.png', fullPage: true });
});

test('Mon espace : une liste de commandes indisponible est signalée, jamais présentée comme « aucune commande », et les demandes de réparation restent affichées', async ({ page }) => {
  await page.route(/\/v1\/orders\?/, (route) => route.fulfill({ status: 503, contentType: 'application/problem+json', headers: { 'access-control-allow-origin': '*' },
    body: JSON.stringify({ status: 503, code: 'UPSTREAM_UNAVAILABLE', title: 'Service indisponible', detail: 'orders-service injoignable' }) }));
  await openDashboard(page);
  await expect(page.getByTestId('dashboard-orders-error')).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId('dashboard-deliveries-unavailable')).toBeVisible();
  await expect(page.getByTestId('dashboard-todo-partial')).toBeVisible();
  await expect(page.getByTestId('dashboard-orders-progress-empty')).toHaveCount(0);
  await expect(page.getByTestId('dashboard-latest-empty')).toHaveCount(0);
  await expect(page.getByTestId('dashboard-repairs')).toBeVisible();
  await page.screenshot({ path: 'test-results/dashboard/2-indisponible.png', fullPage: true });
});

test('Mon espace : sans commande ni demande, des états vides explicites (et rien d\'inventé)', async ({ page }) => {
  await page.route(/\/v1\/orders\?/, (route) => route.fulfill({ status: 200, contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 10 }) }));
  await page.route(/\/v1\/repairs\?/, (route) => route.fulfill({ status: 200, contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 5 }) }));
  await openDashboard(page);
  for (const id of ['dashboard-orders-progress-empty', 'dashboard-deliveries-empty', 'dashboard-latest-empty', 'dashboard-repairs-empty']) await expect(page.getByTestId(id)).toBeVisible();
  await expect(page.getByTestId('dashboard-todo-empty')).toBeVisible();
  await expect(page.locator('[data-testid^="dashboard-order-"]')).toHaveCount(0);
});

test('Mon espace : l\'accès rapide mène aux écrans existants et se parcourt au clavier', async ({ page }) => {
  await openDashboard(page);
  await page.getByTestId('dashboard-all-orders').focus();
  await expect(page.getByTestId('dashboard-all-orders')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('orders')).toBeVisible();
  await clickTab(page, 'tab-dashboard');
  await page.getByTestId('quick-catalog').click();
  await expect(page.getByTestId('catalog-search')).toBeVisible();
  await clickTab(page, 'tab-dashboard');
  await page.getByTestId('quick-repairs').click();
  await expect(page.getByTestId('repairs')).toBeVisible();
});

test('Mon espace sur téléphone : rien n\'est rogné et le tiroir mène au tableau de bord', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openDashboard(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  expect(await clippedElements(page)).toEqual([]);
  await page.screenshot({ path: 'test-results/dashboard/3-telephone.png', fullPage: true });
});

test('Mon espace : un visiteur non connecté est invité à se connecter et ne voit aucune donnée', async ({ page }) => {
  await page.goto('/dashboard');
  await expect(page.getByTestId('dashboard')).toHaveCount(0);
  await expect(page.getByText('réservé au client connecté')).toBeVisible();
});
