/** Aides des tests navigateur : connexion Keycloak réelle, navigation adaptative (bureau/téléphone), appels au helper Python. */
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { expect, type Page } from '@playwright/test';

const here = path.dirname(fileURLToPath(import.meta.url));
export const PYTHON = process.env.PYTHON ?? path.join(here, '..', '..', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
export const HELPER = path.join(here, 'helper.py');
export const GUARD = path.join(here, '..', 'run_guard.py');

/** SKU d'un produit créé par un scénario : marqué par l'identité de l'exécution (tests/run_guard.py), donc purgé par elle seule. */
export const e2eSku = (group: string) => `RL-TST-${process.env.RELOOP_TEST_RUN_ID}-E2E-${group}`;

export const data = () => JSON.parse(readFileSync(path.join(here, '.e2e-data.json'), 'utf8')) as { ok: number; low: number; decline: number; archive: number };

export function helper(...args: (string | number)[]): Record<string, unknown> {
  const out = execFileSync(PYTHON, [HELPER, ...args.map(String)], { encoding: 'utf8' });
  return JSON.parse(out.trim().split('\n').pop()!);
}

/** Ouvre une rubrique de la boutique : directement si elle est visible (bureau, barre inférieure), sinon par le tiroir (téléphone, tablette). */
export async function clickTab(page: Page, tab: string) {
  const direct = page.getByTestId(tab);
  if (await direct.isVisible()) { await direct.click(); return; }
  await page.getByTestId('burger').click();
  await page.getByTestId(`drawer-${tab}`).click();
}

/** Connexion réelle : page Keycloak (PKCE) puis retour dans l'application. Le mot de passe vient de .env (variable d'environnement). */
export async function login(page: Page, user = 'customer.a', tab = 'tab-account', marker = 'account-username') {
  const password = process.env.SEED_USER_PASSWORD;
  if (!password) throw new Error('SEED_USER_PASSWORD absent : lancer via `npm run e2e` (node --env-file=.env)');
  await page.goto('/');
  await page.getByTestId('home-signin').click();
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByTestId('dashboard')).toBeVisible(); // retour dans l'app, connecté : « Mon espace »
  await clickTab(page, tab);
  await expect(page.getByTestId(marker)).toContainText(user);
}

/** Connexion réelle au back-office : porte de connexion → Keycloak (PKCE) → retour. Résout quand le shell (ou la porte « accès refusé ») est affiché. */
export async function loginAdmin(page: Page, user: string, path = '/') {
  const password = process.env.SEED_USER_PASSWORD;
  if (!password) throw new Error('SEED_USER_PASSWORD absent : lancer via `npm run e2e` (node --env-file=.env)');
  await page.goto(path);
  await page.getByTestId('signin-button').click();
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
}

export async function loginAdminOk(page: Page, user: string, path = '/') {
  await loginAdmin(page, user, path);
  await expect(page.getByTestId('app-shell')).toBeVisible();
  // Session affichée dans la barre latérale (bureau) ou, sur téléphone et tablette, dans le tiroir.
  const inline = page.getByTestId('session-user');
  if (await inline.isVisible()) { await expect(inline).toContainText(user); return; }
  await page.getByTestId('burger').click();
  await expect(page.getByTestId('drawer-session-user')).toContainText(user);
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('drawer')).toHaveCount(0);
}

/** Section refusée au rôle : absente du menu, et l'adresse saisie directement affiche le refus (aucune donnée). */
export async function expectRefused(page: Page, id: string) {
  await expect(page.getByTestId(`nav-${id}`)).toHaveCount(0);
  await page.goto(`/${id}`);
  await expect(page.getByTestId('no-right')).toBeVisible();
}

export async function openProduct(page: Page, id: number, search: string) {
  await page.getByTestId('tab-catalog').click();
  await page.getByTestId('catalog-search').fill(search);
  const card = page.getByTestId(`product-${id}`);
  await expect(card).toBeVisible();
  await card.click();
  await expect(page.getByTestId('product-name')).toContainText(search);
}

export const money = (euros: string) => new RegExp(euros.replace(',', ',') + '\\s*€');

/** Éléments visibles dont le bord droit dépasse la fenêtre sans être dans une zone à défilement horizontal : contenu rogné (que le test de défilement du document ne voit pas). */
export async function clippedElements(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const w = window.innerWidth;
    const scrollable = (e: Element | null) => { for (let n = e; n; n = n.parentElement) { const o = getComputedStyle(n).overflowX; if ((o === 'auto' || o === 'scroll') && n.scrollWidth > n.clientWidth) return true; } return false; };
    return Array.from(document.querySelectorAll('[data-testid]')).filter((e) => {
      const r = e.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && r.right > w + 1 && !scrollable(e.parentElement) && getComputedStyle(e).position !== 'fixed';
    }).slice(0, 8).map((e) => `${e.getAttribute('data-testid')} (droite ${Math.round(e.getBoundingClientRect().right)} > ${w})`);
  });
}
