/**
 * Coque jade côté client : barre latérale (groupes, indicateur qui glisse, réduction en rail, infobulles au survol ET au focus), menu du compte au clavier, menu mobile,
 * réduction des animations, et réservation envoyée UNE seule fois malgré un double clic. Captures de référence : docs/evidence/jade-shell/.
 */
import { expect, test, type Page } from '@playwright/test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import { helper, login } from '../support.ts';

const here = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(here, '..', '..', '..', 'docs', 'evidence', 'jade-shell');
fs.mkdirSync(SHOTS, { recursive: true });
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`) });

/** Échantillonne `top` de l'indicateur à chaque image pendant `ms` ms ; renvoie les valeurs (px). */
async function sampleIndicator(page: Page, ms: number) {
  return page.evaluate((duration) => new Promise<number[]>((resolve) => {
    const out: number[] = []; const t0 = performance.now();
    const tick = () => {
      const el = document.querySelector('[data-testid="sidebar-indicator"]') as HTMLElement | null;
      if (el) out.push(Math.round(el.getBoundingClientRect().top * 10) / 10);
      if (performance.now() - t0 < duration) requestAnimationFrame(tick); else resolve(out);
    };
    requestAnimationFrame(tick);
  }), ms);
}

test.describe('Coque jade (client) : bureau 1440 px', () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test('barre latérale : groupes, ligne active menthe qui glisse, réduction en rail, infobulles au survol et au focus', async ({ page }) => {
    await login(page);
    const sidebar = page.getByTestId('sidebar');
    await expect(sidebar).toBeVisible();
    expect((await sidebar.boundingBox())!.width).toBe(248);
    for (const g of ['Boutique', 'Mon espace', 'Compte']) await expect(sidebar.getByRole('heading', { name: g })).toBeVisible();      // groupes de navigation (titres)
    await expect(page.getByTestId('tab-account')).toHaveAttribute('aria-current', 'page');
    const bg = await page.getByTestId('sidebar').evaluate((e) => getComputedStyle(e).backgroundColor);
    expect(bg).toBe('rgb(11, 61, 46)');                                                                       // jade foncé
    await shot(page, 'client-desktop-sidebar');

    // L'indicateur glisse d'une rubrique à l'autre (animation de 220 ms) au lieu de sauter.
    const before = (await page.getByTestId('sidebar-indicator').boundingBox())!.y;
    const sampling = sampleIndicator(page, 700);
    await page.getByTestId('tab-catalog').click();
    const samples = await sampling;
    const after = (await page.getByTestId('sidebar-indicator').boundingBox())!.y;
    expect(after).toBeLessThan(before);
    expect(samples.some((y) => y > after + 2 && y < before - 2)).toBe(true);                                  // au moins une image intermédiaire : le mouvement est animé
    await expect(page.getByTestId('tab-catalog')).toHaveAttribute('aria-current', 'page');

    // Réduction en rail d'icônes.
    await page.getByTestId('sidebar-toggle').click();
    await expect.poll(async () => (await sidebar.boundingBox())!.width).toBe(72);
    await expect(sidebar.getByRole('heading', { name: 'Mon espace' })).toHaveCount(0);                        // titres de groupe masqués
    await expect(page.getByTestId('sidebar-toggle')).toHaveAttribute('aria-expanded', 'false');
    // Le nom de chaque rubrique reste accessible, et une infobulle apparaît au survol…
    await expect(page.getByRole('link', { name: 'Mes réparations' })).toBeVisible();
    await page.getByTestId('tab-repairs').hover();
    await expect(page.getByTestId('sidebar-tooltip')).toHaveText('Mes réparations');
    await page.waitForTimeout(300);                                                                            // fin du fondu de l'infobulle avant la capture
    await shot(page, 'client-desktop-rail-tooltip');
    await page.mouse.move(700, 500);
    await expect(page.getByTestId('sidebar-tooltip')).toHaveCount(0);
    // …et au focus clavier.
    await page.getByTestId('tab-orders').focus();
    await expect(page.getByTestId('sidebar-tooltip')).toHaveText('Mes commandes');
    await page.getByTestId('tab-orders').blur();
    await expect(page.getByTestId('sidebar-tooltip')).toHaveCount(0);
    // Déplier de nouveau.
    await page.getByTestId('sidebar-toggle').click();
    await expect.poll(async () => (await sidebar.boundingBox())!.width).toBe(248);
  });

  test('menu du compte : s’ouvre au clavier, le focus y entre, Échap le ferme et le focus revient au bouton', async ({ page }) => {
    await login(page);
    const btn = page.getByTestId('account-menu');
    await expect(btn).toHaveAttribute('aria-haspopup', 'menu');
    await expect(btn).toHaveAttribute('aria-expanded', 'false');
    await btn.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByTestId('account-menu-panel')).toBeVisible();
    await expect(btn).toHaveAttribute('aria-expanded', 'true');
    await expect(page.getByTestId('account-menu-name')).toContainText('customer.a');
    await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest('[data-testid="account-menu-panel"]'))).toBe(true);
    await shot(page, 'client-desktop-account-menu');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('account-menu-panel')).toHaveCount(0);
    await expect.poll(() => page.evaluate(() => (document.activeElement as HTMLElement | null)?.dataset?.testid)).toBe('account-menu');
    await btn.click();                                                                                        // clic extérieur : fermeture
    await expect(page.getByTestId('account-menu-panel')).toBeVisible();
    await page.mouse.click(700, 600);
    await expect(page.getByTestId('account-menu-panel')).toHaveCount(0);
  });

  test('réduction des animations : l’indicateur de la barre latérale saute sans image intermédiaire', async ({ browser }) => {
    const ctx = await browser.newContext({ baseURL: 'http://localhost:8081', viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
    const page = await ctx.newPage();
    await login(page);
    const before = (await page.getByTestId('sidebar-indicator').boundingBox())!.y;
    const sampling = sampleIndicator(page, 600);
    await page.getByTestId('tab-catalog').click();
    const samples = await sampling;
    const after = (await page.getByTestId('sidebar-indicator').boundingBox())!.y;
    expect(after).not.toBe(before);
    expect(samples.every((y) => Math.abs(y - before) < 2 || Math.abs(y - after) < 2)).toBe(true);           // jamais entre les deux
    await ctx.close();
  });

  test('réservation : un double clic sur « Accepter et réserver » n’envoie qu’UNE requête et ne réserve qu’une pièce', async ({ page }) => {
    const s = helper('repairs-setup') as unknown as { model: string; unit_a: string };
    const r = helper('repair-create', 'customer', s.model) as { id: string };
    await login(page);
    await page.goto(`/repairs/${r.id}`);
    await expect(page.getByTestId('proposal-1')).toBeVisible();
    await expect(page.getByTestId('proposal-compat-1')).toContainText('Compatibilité vérifiée');            // mise en évidence : compatibilité, prix, état, action
    await expect(page.getByTestId('proposal-price-1')).toContainText('€');
    await expect(page.getByTestId('proposal-grade-1')).toContainText('Exemplaire contrôlé');
    await expect(page.getByTestId('proposal-explanation-1')).toHaveCount(0);                                  // raisons dans le volet fermé
    await shot(page, 'client-desktop-proposition');
    const accepts: string[] = [];
    page.on('request', (q) => { if (q.method() === 'POST' && /\/proposals\/[^/]+\/accept$/.test(q.url())) accepts.push(q.url()); });
    await page.getByTestId('accept-1').dblclick();
    await expect(page.getByTestId('repair').getByTestId('repair-status-ACCEPTED')).toBeVisible();
    await page.waitForTimeout(800);
    expect(accepts).toHaveLength(1);                                                                          // une seule requête de réservation
    expect((helper('unit-status', s.unit_a) as { status: string }).status).toBe('RESERVED');
    await expect(page.getByTestId('proposal-status-1')).toContainText('Acceptée');
  });
});

test.describe('Coque jade (client) : téléphone 390 px', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('barre du haut, menu du compte, barre inférieure et menu burger aux couleurs ivoire / jade', async ({ page }) => {
    await login(page);
    await page.goto('/repairs');
    await expect(page.getByTestId('repair-form')).toBeVisible();
    await expect(page.getByTestId('burger')).toBeVisible();
    await expect(page.getByTestId('bottom-bar')).toBeVisible();
    await expect(page.getByTestId('tab-repairs')).toHaveAttribute('aria-current', 'page');
    const topbar = await page.getByTestId('topbar').evaluate((e) => getComputedStyle(e).backgroundColor);
    expect(topbar).toBe('rgb(251, 249, 242)');                                                                // ivoire
    await shot(page, 'client-mobile-repairs');
    await page.getByTestId('account-menu').click();
    await expect(page.getByTestId('account-menu-panel')).toBeVisible();
    await shot(page, 'client-mobile-account-menu');
    await page.keyboard.press('Escape');
    await page.getByTestId('burger').click();
    await expect(page.getByTestId('drawer')).toBeVisible();
    await page.waitForTimeout(450);
    expect(await page.getByTestId('drawer').evaluate((e) => getComputedStyle(e).backgroundColor)).toBe('rgb(11, 61, 46)');
    await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest('[data-testid="drawer"]'))).toBe(true);
    await shot(page, 'client-mobile-menu');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('drawer')).toHaveCount(0);
    await expect.poll(() => page.evaluate(() => (document.activeElement as HTMLElement | null)?.dataset?.testid)).toBe('burger');
  });
});

test('le bouton « Assistant » est visible partout, même pour un visiteur, et l\'invite à se connecter', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByTestId('assistant-launcher')).toBeVisible();
  await page.getByTestId('assistant-launcher').click();
  await expect(page.getByTestId('assistant-guest')).toContainText('connectez-vous');
  await expect(page.getByTestId('assistant-signin')).toBeVisible();
});
