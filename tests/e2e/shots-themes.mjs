// Captures RÉELLES des thèmes clair / sombre : pages de connexion des deux applications, page de connexion Keycloak, puis écrans connectés (back-office, boutique).
// Vérifie au passage que la bascule change vraiment `data-theme` et la couleur de fond calculée, et que le choix survit au rechargement. Script d'observation :
//   node --env-file=../../.env shots-themes.mjs [dossier-de-sortie]
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const OUT = process.argv[2] ?? path.resolve('../../docs/evidence/themes');
fs.mkdirSync(OUT, { recursive: true });
const pw = process.env.SEED_USER_PASSWORD;
const browser = await chromium.launch();
const log = [];
const note = (k, v) => { log.push({ k, v }); console.log('•', k, '→', JSON.stringify(v)); };
const bg = (page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor + ' | html=' + document.documentElement.getAttribute('data-theme'));
const shot = async (page, name) => { await page.waitForTimeout(900); await page.screenshot({ path: path.join(OUT, `${name}.png`) }); console.log('  capture', name); };

for (const [w, h, tag] of [[1440, 900, 'desktop'], [390, 844, 'mobile']]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: 'light' });
  const page = await ctx.newPage();

  // --- back-office : page de connexion de l'application
  await page.goto('http://localhost:8082/');
  await page.getByTestId('signin-gate').waitFor();
  note(`${tag} back-office connexion (clair)`, await bg(page));
  await shot(page, `${tag}-admin-connexion-clair`);
  await page.getByTestId('signin-theme-toggle').click();
  await page.waitForTimeout(500);
  note(`${tag} back-office connexion (après bascule)`, { fond: await bg(page), aria_pressed: await page.getByTestId('signin-theme-toggle').getAttribute('aria-pressed') });
  await shot(page, `${tag}-admin-connexion-sombre`);
  await page.reload();
  await page.getByTestId('signin-gate').waitFor();
  note(`${tag} le choix sombre survit au rechargement`, await bg(page));

  // --- Keycloak
  await page.getByTestId('signin-button').click();
  await page.locator('#username').waitFor();
  note(`${tag} Keycloak (thème hérité du choix système : clair)`, await page.evaluate(() => ({ theme: document.documentElement.getAttribute('data-theme'), bouton: !!document.getElementById('rl-theme-toggle'), fond: getComputedStyle(document.body).backgroundColor })));
  await shot(page, `${tag}-keycloak-connexion-clair`);
  await page.locator('#rl-theme-toggle').click();
  await page.waitForTimeout(500);
  note(`${tag} Keycloak (après bascule)`, await page.evaluate(() => ({ theme: document.documentElement.getAttribute('data-theme'), fond: getComputedStyle(document.body).backgroundColor, champ: getComputedStyle(document.querySelector('#username')).color })));
  await shot(page, `${tag}-keycloak-connexion-sombre`);

  // --- connexion puis back-office en sombre
  await page.locator('#username').fill('admin.demo');
  await page.locator('#password').fill(pw);
  await page.locator('#kc-login').click();
  await page.getByTestId('app-shell').waitFor();
  await page.waitForTimeout(2500);
  note(`${tag} back-office connecté`, await bg(page));
  await shot(page, `${tag}-admin-vue-ensemble-sombre`);
  if (tag === 'desktop') {
    await page.getByTestId('topbar-theme-toggle').click();
    await page.waitForTimeout(600);
    note('desktop back-office : bascule vers clair depuis la barre du haut', await bg(page));
    await shot(page, 'desktop-admin-vue-ensemble-clair');
    await page.getByTestId('nav-orders').click();
    await page.getByTestId('topbar-theme-toggle').click();
    await page.waitForTimeout(600);
    await shot(page, 'desktop-admin-commandes-sombre');
  }
  await ctx.close();

  // --- boutique
  const c2 = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: 'dark' });
  const p2 = await c2.newPage();
  await p2.goto('http://localhost:8081/catalog');
  await p2.getByTestId('signin-gate').waitFor();
  note(`${tag} boutique connexion (système sombre → thème sombre par défaut)`, await bg(p2));
  await shot(p2, `${tag}-boutique-connexion-sombre`);
  await p2.getByTestId('signin-theme-toggle').click();
  await p2.waitForTimeout(500);
  await shot(p2, `${tag}-boutique-connexion-clair`);
  await p2.getByTestId('signin-button').click();
  await p2.locator('#username').waitFor();
  await p2.locator('#username').fill('customer.a');
  await p2.locator('#password').fill(pw);
  await p2.locator('#kc-login').click();
  await p2.getByTestId('app-shell').or(p2.getByTestId('catalog-grid')).first().waitFor({ timeout: 30000 }).catch(() => {});
  await p2.goto('http://localhost:8081/');
  await p2.waitForTimeout(2500);
  note(`${tag} boutique connectée`, await bg(p2));
  await p2.getByTestId('topbar-theme-toggle').click().catch(() => {});
  await p2.waitForTimeout(600);
  await shot(p2, `${tag}-boutique-accueil-sombre`);
  await c2.close();
}
fs.writeFileSync(path.join(OUT, 'observations.json'), JSON.stringify(log, null, 2), 'utf-8');
await browser.close();
