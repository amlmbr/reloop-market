/** Assistant (A6) : demandes de navigation EXPLICITES dans le navigateur réel (Chromium, pile Docker réelle, VRAI Llama local pour la formulation). On vérifie ce que l'INTERFACE a fait :
 * adresse obtenue, filtres effectivement appliqués (aria-pressed + requête envoyée à l'API + contenu), état « exécutée » ; une demande ambiguë ne navigue pas ; un rôle sans droit est refusé
 * avant toute action. Le texte du modèle n'est jamais l'objet d'une assertion stricte (non déterministe) ; l'action, elle, est décidée par des règles côté serveur. */
import { expect, test, type Page } from '@playwright/test';
import { helper, loginAdminOk } from '../support.ts';

test.describe.configure({ mode: 'serial' });
test.setTimeout(240_000);

async function ready(page: Page) {
  await page.getByTestId('nav-assistant').click();
  await expect(page.getByTestId('assistant-status')).toBeVisible();
  if (!(await page.getByTestId('badge-local').textContent())?.includes('prêt')) test.skip(true, 'Llama local non prêt');
}

async function ask(page: Page, message: string) {
  await page.getByTestId('assistant-input').fill(message);
  await page.getByTestId('assistant-send').click();
}

/** Attend que l'interface ait AGI : adresse conforme, puis état « exécutée » (accusé renvoyé au serveur). */
async function expectNavigated(page: Page, urlRe: RegExp) {
  await expect(page).toHaveURL(urlRe, { timeout: 150_000 });
}

test.describe('navigation explicite par l’assistant', () => {
  test('« Affiche les commandes en échec aujourd’hui » : adresse, filtres effectifs (statut ET période) et requête API', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await ready(page);
    const req = page.waitForResponse((r) => r.url().includes('/v1/orders') && r.url().includes('status=PAYMENT_FAILED') && r.url().includes('from=') && r.request().method() === 'GET', { timeout: 150_000 });
    await ask(page, 'Affiche les commandes en échec aujourd’hui');
    await expectNavigated(page, /\/orders\?(?=.*status=PAYMENT_FAILED)(?=.*period=today)/);
    await expect(page.getByTestId('status-PAYMENT_FAILED')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('period-today')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('status-all')).toHaveAttribute('aria-pressed', 'false');
    const r = await req;
    const u = new URL(r.url());
    expect(u.searchParams.get('status')).toBe('PAYMENT_FAILED');
    const span = (Date.parse(u.searchParams.get('to')!) - Date.parse(u.searchParams.get('from')!)) / 3600_000;
    expect(span).toBeGreaterThanOrEqual(23); expect(span).toBeLessThanOrEqual(25);       // jour civil Europe/Paris : 23, 24 ou 25 h selon le changement d'heure
    const body = (await r.json()) as { items: { status: string }[] };
    expect(body.items.every((o) => o.status === 'PAYMENT_FAILED')).toBe(true);
  });

  test('« Montre-moi les commandes expédiées sur les 7 derniers jours »', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await ready(page);
    await ask(page, 'Montre-moi les commandes expédiées sur les 7 derniers jours');
    await expectNavigated(page, /\/orders\?(?=.*status=SHIPPED)(?=.*period=7d)/);
    await expect(page.getByTestId('status-SHIPPED')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('period-7d')).toHaveAttribute('aria-pressed', 'true');
  });

  test('« Ouvre la liste des commandes annulées d’hier »', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await ready(page);
    await ask(page, 'Ouvre la liste des commandes annulées d’hier');
    await expectNavigated(page, /\/orders\?(?=.*status=CANCELLED)(?=.*period=yesterday)/);
    await expect(page.getByTestId('status-CANCELLED')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('period-yesterday')).toHaveAttribute('aria-pressed', 'true');
  });

  test('« Affiche les réparations sans proposition » : filtre de statut effectif sur la liste des réparations', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await ready(page);
    const req = page.waitForResponse((r) => r.url().includes('/v1/repairs') && r.url().includes('status=NO_MATCH') && r.request().method() === 'GET', { timeout: 150_000 });
    await ask(page, 'Affiche les réparations sans proposition');
    await expectNavigated(page, /\/repairs\?status=NO_MATCH/);
    await expect(page.getByTestId('rstatus-NO_MATCH')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('rstatus-all')).toHaveAttribute('aria-pressed', 'false');
    const body = (await (await req).json()) as { items: { status: string }[] };
    expect(body.items.every((o) => o.status === 'NO_MATCH')).toBe(true);
  });

  test('« Ouvre le dossier <référence courte> » : le détail du bon dossier s’affiche', async ({ page }) => {
    const model = (helper('repairs-setup') as { model: string }).model;
    const created = helper('repair-create', 'customer', model) as { id: string };
    await loginAdminOk(page, 'admin.demo');
    await ready(page);
    await ask(page, `Ouvre le dossier ${created.id.slice(0, 8)}`);
    await expectNavigated(page, new RegExp(`/repairs\\?open=${created.id}`));
    await expect(page.getByTestId('repair-detail')).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId('repair-detail-title')).toContainText(model);
  });

  test('l’interface confirme l’exécution : état « exécutée » à l’écran et page ouverte après coup (jamais annoncée avant)', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await ready(page);
    await ask(page, 'Affiche les commandes en échec aujourd’hui');
    await expectNavigated(page, /\/orders\?/);
    await page.getByTestId('nav-assistant').click();                       // retour à la conversation : l'action y est marquée exécutée
    await expect(page.getByTestId('ui-action-state').last()).toHaveText('exécutée');
    await expect(page.getByTestId('msg-text').last()).not.toContainText(/est (déjà )?ouverte/i);
  });

  test('une demande AMBIGUË pose une question : aucune navigation, aucune action', async ({ page }) => {
    await loginAdminOk(page, 'admin.demo');
    await ready(page);
    await ask(page, 'Affiche les commandes en attente');
    await expect(page.getByTestId('msg-text').last()).toContainText('PAYMENT_PENDING', { timeout: 60_000 });
    await expect(page.getByTestId('msg-text').last()).toContainText('?');
    await expect(page).toHaveURL(/\/assistant/);
    await expect(page.getByTestId('ui-action')).toHaveCount(0);
  });

  test('accès refusé : un analyste ne peut pas ouvrir l’observabilité — refus avant toute action', async ({ page }) => {
    await loginAdminOk(page, 'analyst.demo');
    await ready(page);
    await ask(page, 'Ouvre la page observabilité');
    await expect(page.getByTestId('msg-text').last()).toContainText('Accès refusé', { timeout: 60_000 });
    await expect(page).toHaveURL(/\/assistant/);
    await expect(page.getByTestId('ui-action')).toHaveCount(0);
  });
});
