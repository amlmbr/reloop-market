/**
 * Parcours ajoutés le 2026-12-17 : accueil et catalogue publics, retour au parcours après connexion, français / anglais conservé, pied de page, inscription puis fiche client,
 * profil modifiable avec avertissement, absence de débordement de 360 à 1440 px. Captures dans docs/evidence/experience-20261217/.
 */
import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { clickTab, data, helper, login, openProduct } from './../support.ts';

const SHOTS = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'docs', 'evidence', 'experience-20261217', 'captures');
fs.mkdirSync(SHOTS, { recursive: true });
const noOverflow = async (page: Page, where: string) => expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `débordement horizontal : ${where}`).toBeLessThanOrEqual(1);

test('visiteur : accueil, catalogue et fiche publiés sans connexion ; panier puis connexion qui ramène à la commande', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  await expect(page.getByTestId('home-about')).toContainText('réemploi');
  for (const n of [1, 2, 3, 4]) await expect(page.getByTestId(`home-step-${n}`)).toBeVisible();
  await page.getByTestId('home-catalog-public').click();
  await expect(page.getByTestId('catalog-count')).toBeVisible();
  await page.getByTestId('catalog-search').fill('RL-PMP-0002');
  const card = page.getByTestId('catalog').locator('[data-testid^="product-"]').filter({ hasText: 'RL-PMP-0002' }).first();
  await card.click();
  await expect(page.getByTestId('product-guest')).toBeVisible();
  await expect(page.getByTestId('product-demo')).toBeVisible();
  await expect(page.getByTestId('product')).toContainText('Disponibilité après connexion');
  await expect(page.getByTestId('product-attributes')).toContainText('Non renseigné');
  await page.getByTestId('add-to-cart').first().click();
  await clickTab(page, 'tab-cart');
  await page.getByTestId('go-checkout').click();
  await page.getByTestId('signin-signin').or(page.getByRole('button', { name: 'Se connecter' })).first().click();
  await page.locator('#username').fill('customer.a');
  await page.locator('#password').fill(process.env.SEED_USER_PASSWORD!);
  await page.locator('#kc-login').click();
  await expect(page.getByTestId('checkout')).toBeVisible({ timeout: 30_000 });   // retour à la commande engagée
});

test('français / anglais : la boutique est traduite, le choix survit à l\'actualisation ; les références ne changent pas', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  await page.getByTestId('topbar-language').getByTestId('lang-en').click();
  await expect(page.getByTestId('home-catalog-public')).toHaveText('Explore the catalogue');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await page.reload();
  await expect(page.getByTestId('home-catalog-public')).toHaveText('Explore the catalogue');
  await page.getByTestId('home-catalog-public').click();
  await expect(page.getByTestId('catalog')).toContainText('Availability after sign-in');
  await expect(page.getByTestId('catalog')).toContainText('RL-');
  await page.getByTestId('topbar-language').getByTestId('lang-fr').click();
  await expect(page.getByTestId('catalog')).toContainText('Disponibilité après connexion');
});

test('pied de page : chaque lien mène à une page réelle ; aucun contact n\'est inventé', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByTestId('footer-contact')).toContainText("Aucun contact n'est configuré");
  for (const [link, target] of [['footer-about', 'about'], ['footer-privacy', 'privacy'], ['footer-terms', 'terms'], ['footer-credits', 'credits'], ['footer-help-returns', 'help-returns']]) {
    await page.goto('/');
    await page.getByTestId(link).click();
    await expect(page.getByTestId(target)).toBeVisible();
  }
});

test('inscription chez Keycloak, création de la fiche client, retrouvée après reconnexion', async ({ page }) => {
  test.setTimeout(150_000);
  const name = `tst-e2e-${Math.random().toString(16).slice(2, 10)}`;
  const password = `Aa1!${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}`;   // compte d'essai local, jamais écrit
  try {
    await page.goto('/');
    await page.getByTestId('home-signup').click();
    await page.locator('#username').fill(name);
    await page.locator('#password').fill(password);
    await page.locator('#password-confirm').fill(password);
    await page.locator('#email').fill(`${name}@reloop.example`);
    await page.locator('#firstName').fill('Essai');
    await page.locator('#lastName').fill('Inscription');
    await page.locator('input[type="submit"], button[type="submit"]').first().click();
    await expect(page.getByTestId('profile-card')).toBeVisible({ timeout: 30_000 });
    await page.getByTestId('profile-save').isDisabled();
    await page.getByTestId('profile-name').fill('Essai Inscription');
    await page.getByTestId('profile-email').fill(`${name}@reloop.example`);
    await page.getByTestId('profile-city').fill('Lyon');
    await page.getByTestId('profile-save').click();
    await expect(page.getByTestId('profile-saved')).toBeVisible();
    await expect(page.getByTestId('profile-card')).toContainText('Particulier');
    await page.reload();
    await expect(page.getByTestId('profile-city')).toHaveValue('Lyon', { timeout: 30_000 });

    // déconnexion puis reconnexion : la fiche est toujours là
    await page.getByTestId('signout').click();
    await expect(page.getByTestId('home-signin')).toBeVisible({ timeout: 30_000 });
    await page.getByTestId('home-signin').click();
    await page.locator('#username').fill(name);
    await page.locator('#password').fill(password);
    await page.locator('#kc-login').click();
    await expect(page.getByTestId('dashboard')).toBeVisible({ timeout: 30_000 });
    await clickTab(page, 'tab-account');
    await expect(page.getByTestId('profile-city')).toHaveValue('Lyon');

    // le nouveau compte commande pour lui-même
    await openProduct(page, data().ok, "E2E Pompe d'essai OK");   // produit d'essai : la purge de fin de passe retire la commande et ce compte
    await page.getByTestId('add-to-cart').first().click();
    await clickTab(page, 'tab-cart');
    await page.getByTestId('go-checkout').click();
    await page.getByTestId('confirm-order').click();
    await expect(page.getByTestId('order-detail').or(page.locator('[data-testid^="order-status-"]')).first()).toBeVisible({ timeout: 30_000 });
    await page.screenshot({ path: path.join(SHOTS, 'nouveau-compte-commande.png') });
  } finally {
    helper('user-delete', name);
  }
});

test('profil : avertissement avant de quitter un formulaire modifié, annulation, enregistrement conservé', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page);
  const phone = page.getByTestId('profile-phone');
  const before = await phone.inputValue();
  await phone.fill('0199999999');
  page.once('dialog', (d) => void d.dismiss());                                         // « rester »
  await page.getByTestId('tab-catalog').click();
  await expect(page.getByTestId('profile-card')).toBeVisible();
  await page.getByTestId('profile-cancel').click();
  await expect(phone).toHaveValue(before);
  await phone.fill('0188888888');
  await page.getByTestId('profile-save').click();
  await expect(page.getByTestId('profile-saved')).toBeVisible();
  await page.reload();
  await expect(page.getByTestId('profile-phone')).toHaveValue('0188888888', { timeout: 30_000 });
  await page.getByTestId('profile-phone').fill(before);                                  // on rétablit la fiche de démonstration
  if (before !== '0188888888') { await page.getByTestId('profile-save').click(); await expect(page.getByTestId('profile-saved')).toBeVisible(); }
});

test('sécurité du compte et mot de passe oublié : ce que Keycloak propose réellement (captures)', async ({ page }) => {
  await login(page);
  const [account] = await Promise.all([page.context().waitForEvent('page'), page.getByTestId('account-security').click()]);
  await account.waitForLoadState('domcontentloaded');
  expect(account.url()).toContain('/realms/reloop/account');
  await account.waitForTimeout(3000);
  await account.screenshot({ path: path.join(SHOTS, 'keycloak-console-de-compte.png') });
  const visitor = await (await page.context().browser()!.newContext({ baseURL: 'http://localhost:8081' })).newPage();
  await visitor.goto('/');
  await visitor.getByTestId('home-signin').click();
  await visitor.locator('#username').waitFor();
  const forgot = visitor.locator('a[href*="reset-credentials"]');
  if (await forgot.count()) {
    await forgot.click();
    await visitor.locator('#username').fill('customer.a');
    await visitor.locator('input[type="submit"], button[type="submit"]').first().click();
    await visitor.waitForTimeout(2000);
    await visitor.screenshot({ path: path.join(SHOTS, 'keycloak-mot-de-passe-oublie.png') });
    test.info().annotations.push({ type: 'mot de passe oublié', description: (await visitor.locator('body').innerText()).slice(0, 300) });
    console.log('MOT_DE_PASSE_OUBLIE:', (await visitor.locator('body').innerText()).replace(/\s+/g, ' ').slice(0, 300));
  } else {
    console.log('MOT_DE_PASSE_OUBLIE: aucun lien sur la page de connexion');
  }
});

test('clavier, menu du téléphone et erreurs de saisie (captures FR et EN)', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page);
  for (const lang of ['fr', 'en'] as const) {
    for (const [width, height, device] of [[390, 844, 'telephone'], [768, 1024, 'tablette'], [1440, 900, 'bureau']] as const) {
      await page.setViewportSize({ width, height });
      await page.goto('/account');
      await expect(page.getByTestId('profile-card')).toBeVisible({ timeout: 30_000 });
      await page.getByTestId('account-language').getByTestId(`lang-${lang}`).click();
      await page.getByTestId('profile-country_code').fill('F');
      await page.getByTestId('profile-save').click();
      await expect(page.getByTestId('profile-card')).toContainText(lang === 'fr' ? 'Deux lettres' : 'Two letters');
      await page.getByTestId('profile-country_code').scrollIntoViewIfNeeded();
      await page.screenshot({ path: path.join(SHOTS, `formulaire-erreur-${device}-${lang}.png`) });
      await page.getByTestId('profile-cancel').click();
      await noOverflow(page, `formulaire ${width}px ${lang}`);
      if (width === 390) {
        await page.getByTestId('burger').click();
        await expect(page.getByTestId('drawer')).toBeVisible();
        await page.waitForTimeout(600);   // fin de l'animation du tiroir avant la capture
        await page.screenshot({ path: path.join(SHOTS, `menu-${device}-${lang}.png`) });
        await page.keyboard.press('Escape');
        await expect(page.getByTestId('drawer')).toHaveCount(0);
      }
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/account');
  await expect(page.getByTestId('profile-card')).toBeVisible({ timeout: 30_000 });
  await page.getByTestId('profile-contact_name').focus();
  await page.keyboard.press('Tab');
  expect(await page.evaluate(() => (document.activeElement as HTMLElement | null)?.dataset?.testid)).toBe('profile-phone');
  await page.getByTestId('account-language').getByTestId('lang-fr').click();
});

test('mise en page : ni débordement ni bouton masqué de 360 à 1440 px, en français et en anglais (captures)', async ({ page }) => {
  test.setTimeout(150_000);
  for (const lang of ['fr', 'en']) {
    for (const [width, height, device] of [[360, 760, 'telephone'], [390, 844, 'telephone-390'], [768, 1024, 'tablette'], [1024, 768, 'paysage'], [1440, 900, 'bureau']] as const) {
      await page.setViewportSize({ width, height });
      await page.goto('/');
      await page.evaluate((l) => localStorage.setItem('reloop.lang', JSON.stringify({ lang: l, at: Date.now() })), lang);
      for (const [route, id] of [['/', 'home'], ['/catalog', 'catalog'], ['/product/1001', 'product'], ['/account', 'account'], ['/about', 'about']] as const) {
        await page.goto(route);
        await expect(page.getByTestId(id)).toBeVisible();
        await noOverflow(page, `${route} ${width}px ${lang}`);
        if (width === 390 || width === 768 || width === 1440) await page.screenshot({ path: path.join(SHOTS, `${id}-${device}-${lang}.png`) });
      }
    }
  }
});
