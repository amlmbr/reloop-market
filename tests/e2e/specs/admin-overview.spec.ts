/**
 * Back-office, coque jade et vue d'ensemble de l'atelier : composition (indicateurs, graphique à côté de « À traiter », dossiers récents), période qui agit sur les blocs,
 * distinction zéro / période sans données / service indisponible, liens vers les vues filtrées, animations jouées une seule fois, réduction du mouvement.
 * Captures de référence : docs/evidence/jade-shell/.
 */
import { expect, test, type Page } from '@playwright/test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import { clippedElements, data, helper, loginAdminOk } from '../support.ts';

const here = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(here, '..', '..', '..', 'docs', 'evidence', 'jade-shell');
fs.mkdirSync(SHOTS, { recursive: true });
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
const CORS = { 'access-control-allow-origin': 'http://localhost:8082' };
const problem = (status: number, code: string) => ({ status, headers: CORS, contentType: 'application/problem+json', body: JSON.stringify({ status, code, title: 'Service Unavailable', correlation_id: 'e2e-ov' }) });
const box = async (page: Page, id: string) => (await page.getByTestId(id).boundingBox())!;

async function overview(page: Page, user = 'admin.demo') {
  // E2E_CPU_THROTTLE=6 ralentit le processeur du navigateur (CDP) : reproduit la charge d'une passe complète pour vérifier que les scénarios n'en dépendent pas.
  if (process.env.E2E_CPU_THROTTLE) await (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', { rate: Number(process.env.E2E_CPU_THROTTLE) });
  await loginAdminOk(page, user);
  await expect(page.getByTestId('kpi-orders')).toBeVisible({ timeout: 30_000 });
}

/** Journal des animations CSS démarrées (noms des animations d'entrée de Reanimated) : sert à prouver qu'une animation n'est PAS rejouée. */
async function trackAnimations(page: Page) {
  await page.evaluate(() => {
    const w = window as unknown as { __anims: string[]; __hook?: boolean };
    w.__anims = [];
    if (!w.__hook) { w.__hook = true; document.addEventListener('animationstart', (e) => { w.__anims.push((e as AnimationEvent).animationName); }, true); }
  });
}
const animations = (page: Page) => page.evaluate(() => (window as unknown as { __anims: string[] }).__anims ?? []);

test.describe('Back-office jade : bureau 1440 px', () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test('composition : indicateurs en haut, graphique à côté de « À traiter », dossiers récents en dessous ; période et fraîcheur affichées', async ({ page }) => {
    const model = (helper('repairs-setup') as { model: string }).model;
    const r = helper('repair-create', 'customer', model) as { id: string };      // un dossier récent pour la liste
    await overview(page);
    await expect(page.getByTestId('recent-repairs')).toBeVisible();
    const kpi = await box(page, 'kpi-orders'); const chart = await box(page, 'chart-area'); const todo = await box(page, 'todo'); const recent = await box(page, 'recent-repairs');
    expect(kpi.y + kpi.height).toBeLessThanOrEqual(chart.y);                               // indicateurs AU-DESSUS
    expect(todo.x).toBeGreaterThan(chart.x + chart.width - 1);                              // « À traiter » À CÔTÉ (à droite) du graphique
    expect(Math.abs(todo.y - (await box(page, 'chart-area')).y)).toBeLessThan(120);         // même rangée
    expect(recent.y).toBeGreaterThan(Math.max(chart.y + chart.height, todo.y + todo.height) - 2);   // dossiers récents EN DESSOUS
    for (const id of ['kpi-orders', 'kpi-revenue', 'kpi-repairs', 'kpi-stock']) await expect(page.getByTestId(id)).toBeVisible();
    await expect(page.getByTestId('dash-period')).toContainText('Période : les 30 derniers jours');
    await expect(page.getByTestId('freshness')).toContainText('Fraîcheur');
    await expect(page.getByTestId('freshness')).toContainText('Europe/Paris');
    await expect(page.getByTestId('recent-row-' + r.id)).toBeVisible();                     // le dossier créé apparaît, avec son statut
    await expect(page.getByTestId('kpi-repairs-value')).not.toHaveText('—');
    await shot(page, 'admin-desktop-overview');
    expect(await clippedElements(page)).toEqual([]);
  });

  test('la période agit sur les blocs : fenêtre de 24 h sans données (« — », pas « 0 »), place du graphique conservée, « Élargir »', async ({ page }) => {
    await overview(page);
    const total24 = Number(helper('orders-since', 24).total);
    const h30 = (await box(page, 'chart-area')).height;
    await page.getByTestId('period-24').click();
    await expect(page.getByTestId('dash-period')).toContainText('dernières 24 heures');
    expect(Math.abs((await box(page, 'chart-area')).height - h30)).toBeLessThan(2);          // la place du graphique ne saute pas
    if (total24 === 0) {
      await expect(page.getByTestId('kpi-orders-empty')).toContainText('Période sans données');
      await expect(page.getByTestId('kpi-orders-value')).toHaveText('—');                     // pas un zéro mesuré
      await expect(page.getByTestId('orders-chart-empty')).toContainText('Aucune commande sur cette période');
      await expect(page.getByTestId('orders-chart-empty')).toContainText('Période sans données');
      await shot(page, 'admin-desktop-periode-sans-donnees');
      await page.getByTestId('period-widen').click();
      await expect(page.getByTestId('dash-period')).toContainText('30 derniers jours');
      await expect(page.getByTestId('orders-chart')).toBeVisible();
      await expect(page.getByTestId('kpi-orders-empty')).toHaveCount(0);
    } else {
      await expect(page.getByTestId('kpi-orders-value')).toHaveText(String(total24));
    }
  });

  test('zéro, période sans données et service indisponible sont trois états distincts', async ({ page }) => {
    // Zéro réel : le stock répond et aucune référence n'est sous son seuil.
    await page.route(/\/v1\/inventory(\?|$)/, (r) => r.fulfill({ status: 200, headers: CORS, contentType: 'application/json',
      body: JSON.stringify({ items: [{ product_id: 1, warehouse_id: 1, quantity_on_hand: 10, quantity_reserved: 0, quantity_available: 10, reorder_threshold: 2, is_low: false }], total: 1, page: 1, page_size: 100 }) }));
    // Service indisponible : les commandes répondent 503.
    await page.route(/\/v1\/orders(\?|$)/, (r) => r.fulfill(problem(503, 'UPSTREAM_UNAVAILABLE')));
    await loginAdminOk(page, 'admin.demo');
    await expect(page.getByTestId('kpi-stock')).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId('kpi-stock-value')).toHaveText('0');
    await expect(page.getByTestId('kpi-stock-zero')).toContainText('Aucune référence sous son seuil');     // ZÉRO
    await expect(page.getByTestId('kpi-orders-unavailable')).toBeVisible();                                 // INDISPONIBLE
    await expect(page.getByTestId('kpi-orders-value')).toHaveCount(0);                                      // jamais présenté comme « 0 »
    await expect(page.getByTestId('kpi-orders-empty')).toHaveCount(0);                                     // ni comme « période sans données »
    await expect(page.getByTestId('overview-error')).toBeVisible();
    await expect(page.getByTestId('todo-unavailable-payments')).toContainText('PAS que tout va bien');
    await expect(page.getByTestId('todo-empty')).toHaveCount(0);                                            // « rien à traiter » n'est pas affiché quand une source manque
    await shot(page, 'admin-desktop-etats-distincts');
    await page.unroute(/\/v1\/orders(\?|$)/);
    await page.getByRole('button', { name: 'Réessayer' }).first().click();
    await expect(page.getByTestId('kpi-orders-unavailable')).toHaveCount(0, { timeout: 30_000 });
  });

  test('« À traiter » : chaque alerte ouvre la vue filtrée correspondante', async ({ page }) => {
    const model = (helper('repairs-setup') as { model: string }).model;
    helper('repair-create', 'customer', model);                                                              // un dossier avec pièce proposée (MATCHED)
    await page.route(/\/v1\/inventory(\?|$)/, (r) => (/low_only=true/.test(r.request().url()) || !/low_only/.test(r.request().url())
      ? r.fulfill({ status: 200, headers: CORS, contentType: 'application/json', body: JSON.stringify({ items: [{ product_id: 7, warehouse_id: 1, quantity_on_hand: 1, quantity_reserved: 0, quantity_available: 1, reorder_threshold: 5, is_low: true }], total: 1, page: 1, page_size: 100 }) })
      : r.fallback()));
    await overview(page);
    // Paiements refusés → Commandes filtrées (statut + période), dont le total égale le compte annoncé.
    const pay = page.getByTestId('todo-item-payments');
    if (await pay.isVisible()) {
      const n = Number(((await pay.innerText()).match(/(\d+) paiement/) ?? [])[1]);
      await pay.click();
      await expect(page).toHaveURL(/\/orders\?.*status=PAYMENT_FAILED/);
      await expect(page).toHaveURL(/from=.*&to=|to=.*&from=/);                                              // fenêtre EXACTE du tableau de bord (plus de jours civils)
      await expect(page.getByTestId('orders-window')).toBeVisible();
      await expect(page.getByTestId('orders-count')).toContainText(`${n} commande`);
      await page.goBack();
      await expect(page.getByTestId('kpi-orders')).toBeVisible();
    }
    // Stock sous le seuil → Logistique, section Stock, filtre « sous le seuil ».
    const lowReq = page.waitForRequest((q) => /\/v1\/inventory/.test(q.url()) && /low_only=true/.test(q.url()));
    await page.getByTestId('todo-item-stock').click();
    await expect(page).toHaveURL(/\/logistics\?.*section=stock/);
    await lowReq;                                                                                           // la vue demande bien « sous le seuil seulement »
    await page.goBack();
    // Dossier avec pièce proposée → Réparations filtrées par statut.
    await expect(page.getByTestId('todo-item-matched')).toBeVisible();
    await page.getByTestId('todo-item-matched').click();
    await expect(page).toHaveURL(/\/repairs\?.*status=MATCHED/);
    await expect(page.getByTestId('repairs-count')).toBeVisible();
    await page.goBack();
    // Dossiers récents → ouverture directe du dossier.
    await page.locator('[data-testid^="recent-row-"]').first().click();
    await expect(page).toHaveURL(/\/repairs\?.*open=/);
    await expect(page.getByTestId('repair-detail')).toBeVisible();
  });

  test('animations : les cartes arrivent UNE fois ; période et actualisation en arrière-plan ne les rejouent pas', async ({ page }) => {
    await page.addInitScript(() => { const w = window as unknown as { __early: string[] }; w.__early = []; document.addEventListener('animationstart', (e) => { w.__early.push((e as AnimationEvent).animationName); }, true); });
    await overview(page);
    await page.waitForTimeout(1200);
    const early = await page.evaluate(() => (window as unknown as { __early: string[] }).__early);
    expect(early.filter((n) => /FadeInDown/.test(n)).length).toBeGreaterThanOrEqual(7);                    // 4 indicateurs + graphique + « À traiter » + dossiers : arrivée une fois
    await trackAnimations(page);
    // Actualisation en arrière-plan : la requête part vraiment, mais aucune animation d'arrivée ne redémarre.
    const refetch = page.waitForRequest((q) => /\/v1\/orders/.test(q.url()));
    await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')));
    await refetch;
    await page.waitForTimeout(1500);
    expect((await animations(page)).filter((n) => /FadeInDown/.test(n))).toEqual([]);
    // Changement de période : seul le tracé du graphique se renouvelle (fondu court), pas les cartes.
    await page.getByTestId('period-168').click();
    await expect(page.getByTestId('dash-period')).toContainText('7 derniers jours');
    await page.waitForTimeout(1500);
    const after = await animations(page);
    expect(after.filter((n) => /FadeInDown/.test(n))).toEqual([]);
    expect(after.some((n) => /FadeIn(?!D)/.test(n))).toBe(true);
  });

  test('réduction des animations : aucune animation d’arrivée ni de changement de période', async ({ browser }) => {
    const ctx = await browser.newContext({ baseURL: 'http://localhost:8082', viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
    const page = await ctx.newPage();
    await page.addInitScript(() => { const w = window as unknown as { __early: string[] }; w.__early = []; document.addEventListener('animationstart', (e) => { w.__early.push((e as AnimationEvent).animationName); }, true); });
    await overview(page);
    await page.getByTestId('period-168').click();
    await expect(page.getByTestId('dash-period')).toContainText('7 derniers jours');
    await page.waitForTimeout(1200);
    const names = await page.evaluate(() => (window as unknown as { __early: string[] }).__early);
    expect(names.filter((n) => /Fade/.test(n))).toEqual([]);
    await ctx.close();
  });

  test('barre latérale du back-office : groupes, rail avec infobulle, focus clavier visible, droits conservés', async ({ page }) => {
    await overview(page);
    const sidebar = page.getByTestId('sidebar');
    for (const g of ['Opérations', 'Pilotage']) await expect(sidebar.getByText(g, { exact: true })).toBeVisible();
    await expect(page.getByTestId('nav-overview')).toHaveAttribute('aria-current', 'page');
    await page.getByTestId('nav-orders').focus();
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Tab');                                                                       // focus obtenu AU CLAVIER : anneau visible
    expect(await page.getByTestId('nav-orders').evaluate((e) => { const s = getComputedStyle(e); return `${s.outlineStyle} ${s.outlineWidth}`; })).toBe('solid 3px');
    await page.getByTestId('sidebar-toggle').click();
    await expect.poll(async () => (await sidebar.boundingBox())!.width).toBe(72);
    await page.getByTestId('nav-logistics').hover();
    await expect(page.getByTestId('sidebar-tooltip')).toHaveText('Logistique');
    await page.waitForTimeout(300);
    await shot(page, 'admin-desktop-rail-tooltip');
    await page.getByTestId('nav-observability').focus();
    await expect(page.getByTestId('sidebar-tooltip')).toHaveText('Observabilité');
        await page.getByTestId('account-menu').click();
    await expect(page.getByTestId('account-menu-name')).toContainText('admin.demo');
    await page.keyboard.press('Escape');
  });


  test('le lien « Commandes » reprend la fenêtre réellement utilisée par le tableau de bord : même compte que l’API, y compris pour une commande venant d’être créée', async ({ page }) => {
    const o = helper('order', 'customer', data().ok, 1) as { id: number };   // produit d'essai de la configuration globale (ne JAMAIS appeler `helper setup` ici : il purge ces produits pour les autres fichiers)
    const created = Date.parse((helper('order-created', o.id) as { created_at: string }).created_at);
    await overview(page);
    await page.getByTestId('period-24').click();
    await expect(page.getByTestId('dash-period')).toContainText('dernières 24 heures');
    await expect(page.getByTestId('dash-period')).not.toContainText('mise à jour en cours');                // les chiffres reçus sont bien ceux de la fenêtre de 24 h
    await expect(page.getByTestId('kpi-orders-value')).not.toHaveText('—');                                  // la commande toute neuve est dans la fenêtre
    const settled = async (id: string) => {                                                                 // valeur FINALE du nombre animé : deux lectures identiques à 500 ms d'intervalle (pas un délai fixe : l'animation dure 700 ms sur l'horloge du navigateur, plus sous charge)
      let last = '';
      await expect.poll(async () => { const a = await page.getByTestId(id).innerText(); const same = a === last; last = a; await page.waitForTimeout(500); return same && /^\d+$/.test(a) ? a : null; }, { timeout: 20_000, message: `valeur de ${id} non stabilisée` }).not.toBeNull();
      return Number(last);
    };
    const shown = await settled('kpi-orders-value');
    expect(shown).toBeGreaterThanOrEqual(1);
    await page.getByTestId('kpi-orders').click();
    await page.waitForURL(/from=.*to=|to=.*from=/);                                                          // la navigation vers la page Commandes doit être terminée avant de lire la fenêtre dans l'URL
    const u = new URL(page.url());
    const from = u.searchParams.get('from')!; const to = u.searchParams.get('to')!;
    expect(Date.parse(to) - Date.parse(from)).toBe(24 * 3600_000);                                           // 24 h exactement, bornes en ISO UTC
    expect(Date.parse(to)).toBeGreaterThanOrEqual(created);                                                 // la fin de fenêtre n'est pas avant la création de la commande
    await expect(page.getByTestId('orders-window')).toContainText('Fenêtre du tableau de bord');
    await expect(page.getByTestId('orders-count')).toContainText(/\d+ commande/);
    const listed = Number(/(\d+) commande/.exec(await page.getByTestId('orders-count').innerText())![1]);
    const api = Number((helper('orders-window', from, to) as { total: number }).total);
    // Un seul message qui porte TOUTES les valeurs : si l'égalité échoue un jour, la cause (borne, arrondi, commande créée entre deux lectures) se lit directement.
    const ctx = `tableau de bord=${shown}, page Commandes=${listed}, API=${api}, fenêtre=[${from}, ${to}[, commande créée à ${new Date(created).toISOString()}, fuseau navigateur=${await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone)}`;
    expect(listed, ctx).toBe(api);                                                                          // page Commandes = lecture directe de l'API sur la même fenêtre
    expect(shown, ctx).toBe(api);                                                                           // tableau de bord = API
    await shot(page, 'admin-desktop-commandes-fenetre');
    await page.getByTestId('orders-window-clear').click();                                                  // « Toutes » : la fenêtre disparaît
    await expect(page.getByTestId('orders-window')).toHaveCount(0);
  });

  test('commande à la borne : [début, fin[ — incluse à la borne basse, exclue à la borne haute, côté page Commandes et côté API', async ({ page }) => {
    const o = helper('order', 'customer', data().ok, 1) as { id: number };   // produit d'essai de la configuration globale (ne JAMAIS appeler `helper setup` ici : il purge ces produits pour les autres fichiers)
    const c = (helper('order-created', o.id) as { created_at: string }).created_at;       // instant exact de création, tel que le renvoie l'API
    const ms = Date.parse(c);
    const iso = (t: number) => new Date(t).toISOString();
    const cases: [string, number, number, number][] = [
      ['borne basse = création : INCLUSE', ms, ms + 1, 1],
      ['borne basse = création + 1 ms : exclue', ms + 1, ms + 2, 0],
      ['borne haute = création : EXCLUE', ms - 1, ms, 0],
      ['borne haute = création + 1 ms : incluse', ms - 1, ms + 1, 1],
    ];
    await loginAdminOk(page, 'admin.demo', '/');
    for (const [label, from, to, expected] of cases) {
      expect(Number((helper('orders-window', iso(from), iso(to)) as { total: number }).total), `API : ${label}`).toBe(expected);
      await page.goto(`/orders?from=${encodeURIComponent(iso(from))}&to=${encodeURIComponent(iso(to))}`);
      if (expected === 0) await expect(page.getByTestId('orders-empty'), `page : ${label}`).toBeVisible();
      else await expect(page.getByTestId('orders-count'), `page : ${label}`).toContainText('1 commande');
    }
    // Des bornes invalides ne sont JAMAIS appliquées telles quelles : pas de fenêtre, la liste complète reste disponible.
    await page.goto('/orders?from=hier&to=demain');
    await expect(page.getByTestId('orders-window')).toHaveCount(0);
    await expect(page.getByTestId('orders-count')).toBeVisible();
  });

  test('commandes aux bornes de la fenêtre du tableau de bord (horloge figée) : [T−24 h, T[ — incluse en bas, exclue en haut ; le lien transmet ces bornes', async ({ page }) => {
    const T = Math.floor(Date.now() / 1000) * 1000;
    const iso = (t: number) => new Date(t).toISOString();
    const mk = (id: number, t: number) => ({ id, status: 'PAID', total_cents: 1000, currency: 'EUR', created_at: iso(t), customer_id: 1, items: [] });
    const H = 24 * 3600_000;
    const orders = [mk(1, T - H - 1), mk(2, T - H), mk(3, T - 1), mk(4, T)];      // 1 : période précédente ; 2 et 3 : dans la fenêtre ; 4 : exactement à la borne haute
    await page.route(/\/v1\/orders(\?|$)/, (r) => r.fulfill({ status: 200, headers: CORS, contentType: 'application/json', body: JSON.stringify({ items: orders, total: orders.length, page: 1, page_size: 100 }) }));
    await page.clock.setFixedTime(T);
    await overview(page);
    await page.getByTestId('period-24').click();
    await expect(page.getByTestId('dash-period')).toContainText('dernières 24 heures');
    await expect(page.getByTestId('kpi-orders-value')).toHaveText('2');                                      // B (borne basse, incluse) et C ; ni A (avant) ni D (borne haute)
    await page.getByTestId('kpi-orders').click();
    await expect(page).toHaveURL(/\/orders\?.*from=/);                                                      // attend la navigation avant de lire l'adresse (course constatée sous charge)
    const u = new URL(page.url());
    expect(u.searchParams.get('from')).toBe(iso(T - H));                                                    // bornes EXACTES de la fenêtre affichée
    expect(u.searchParams.get('to')).toBe(iso(T));
  });

  for (const collapsed of [false, true]) {
    test(`« À traiter » : la dernière ligne reste entière et lisible avant le tableau des dossiers (barre latérale ${collapsed ? 'réduite' : 'ouverte'})`, async ({ page }) => {
      const model = (helper('repairs-setup') as { model: string }).model;
      helper('repair-create', 'customer', model);                                                            // garantit au moins une ligne « dossier »
      await overview(page);
      if (collapsed) { await page.getByTestId('sidebar-toggle').click(); await expect.poll(async () => (await box(page, 'sidebar')).width).toBe(72); }
      await expect(page.locator('[data-testid^="todo-item-"]').first()).toBeVisible();
      await page.waitForTimeout(700);                                                                         // fin des animations d'arrivée
      const todo = await box(page, 'todo'); const recent = await box(page, 'recent-repairs');
      const items = page.locator('[data-testid^="todo-item-"]');
      const n = await items.count();
      expect(n).toBeGreaterThanOrEqual(2);
      const last = (await items.nth(n - 1).boundingBox())!;
      expect(last.y + last.height).toBeLessThanOrEqual(todo.y + todo.height + 0.5);                          // la dernière ligne est DANS la carte (rien ne déborde)
      expect(todo.y + todo.height).toBeLessThanOrEqual(recent.y - 4);                                         // et la carte finit avant le tableau des dossiers
      expect(await items.nth(n - 1).evaluate((e) => (e as HTMLElement).scrollWidth <= (e as HTMLElement).clientWidth + 1)).toBe(true);
      await shot(page, `admin-desktop-a-traiter-${collapsed ? 'reduite' : 'ouverte'}`);
      await page.evaluate(() => document.querySelector('[data-testid="todo"]')!.scrollIntoView({ block: 'center' }));
      await shot(page, `admin-desktop-a-traiter-${collapsed ? 'reduite' : 'ouverte'}-bas`);
    });
  }

  test('droits : un compte catalogue voit la même vue mais les blocs sans droit sont annoncés « réservé », pas « 0 » ni « indisponible »', async ({ page }) => {
    await loginAdminOk(page, 'catalog.demo');
    await expect(page.getByTestId('kpi-orders-denied')).toBeVisible({ timeout: 30_000 });                  // droit absent ≠ indisponible ≠ zéro
    await expect(page.getByTestId('kpi-repairs-denied')).toBeVisible();
    await expect(page.getByTestId('kpi-orders-unavailable')).toHaveCount(0);
  });
});

test.describe('Back-office jade : téléphone 390 px', () => {
  test.use({ viewport: { width: 390, height: 844 } });


  test('en-tête mobile compact : titre, période en une ligne, détails de fraîcheur repliés, premiers indicateurs visibles sans défiler beaucoup', async ({ page }) => {
    await overview(page);
    await expect(page.getByTestId('page-title')).toBeVisible();
    await expect(page.getByTestId('period-switch')).toBeVisible();
    const sw = await box(page, 'period-switch');
    expect(sw.x + sw.width).toBeLessThanOrEqual(390);                                                         // le sélecteur tient dans l'écran
    expect(sw.height).toBeLessThan(60);
    await expect(page.getByTestId('freshness-details')).toHaveCount(0);                                       // détail replié par défaut
    await expect(page.getByTestId('freshness-toggle')).toContainText('Fraîcheur : lu à');
    const kpi = await box(page, 'kpi-orders');
    expect(kpi.y).toBeLessThan(330);                                                                          // avant : ~380 px de texte avant le premier indicateur
    expect(kpi.y + 60).toBeLessThan(844);                                                                     // le premier indicateur est lisible sans défiler
    await shot(page, 'admin-mobile-entete-compact');
    await page.getByTestId('freshness-toggle').click();
    await expect(page.getByTestId('freshness-toggle')).toHaveAttribute('aria-expanded', 'true');
    await expect(page.getByTestId('freshness-details')).toContainText('Europe/Paris');
    await expect(page.getByTestId('freshness-details')).toContainText('Fraîcheur');
    await shot(page, 'admin-mobile-fraicheur-ouverte');
  });

  test('« À traiter » sur téléphone : dernière ligne entière avant les dossiers récents', async ({ page }) => {
    const model = (helper('repairs-setup') as { model: string }).model;
    helper('repair-create', 'customer', model);
    await overview(page);
    await expect(page.locator('[data-testid^="todo-item-"]').first()).toBeVisible();
    await page.waitForTimeout(700);
    const todo = await box(page, 'todo'); const recent = await box(page, 'recent-repairs');
    const items = page.locator('[data-testid^="todo-item-"]');
    const n = await items.count();
    const last = (await items.nth(n - 1).boundingBox())!;
    expect(last.y + last.height).toBeLessThanOrEqual(todo.y + todo.height + 0.5);
    expect(todo.y + todo.height).toBeLessThanOrEqual(recent.y - 4);
    await page.evaluate(() => document.querySelector('[data-testid="todo"]')!.scrollIntoView({ block: 'end' }));
    await page.waitForTimeout(300);
    await shot(page, 'admin-mobile-a-traiter-bas');
    expect(await clippedElements(page)).toEqual([]);
  });

  test('menu burger jade, navigation du bas, indicateurs empilés, pas de contenu rogné', async ({ page }) => {
    await overview(page);
    await expect(page.getByTestId('burger')).toBeVisible();
    await expect(page.getByTestId('bottom-bar')).toBeVisible();
    await expect(page.getByTestId('sidebar')).toHaveCount(0);
    await expect(page.getByTestId('nav-overview')).toHaveAttribute('aria-current', 'page');
    await expect(page.getByTestId('todo')).toBeVisible();
    await shot(page, 'admin-mobile-overview');
    expect(await clippedElements(page)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.getByTestId('burger').click();
    await expect(page.getByTestId('drawer')).toBeVisible();
    await page.waitForTimeout(450);
    expect(await page.getByTestId('drawer').evaluate((e) => getComputedStyle(e).backgroundColor)).toBe('rgb(11, 61, 46)');
    await shot(page, 'admin-mobile-menu');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('drawer')).toHaveCount(0);
    await page.getByTestId('period-24').click();
    await expect(page.getByTestId('dash-period')).toContainText('24 heures');
    await shot(page, 'admin-mobile-periode');
  });
});
