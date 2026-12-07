// Captures RÉELLES de la recette A1–A10 (client + back-office, Chromium, applications exportées servies sur 8081/8082, pile Docker réelle).
// Script d'observation (pas un test) : il lit les identifiants de dossier / exemplaire / brouillon produits par scripts/acceptance_innovations.py
// (docs/evidence/innovations-acceptance/*.json) et écrit les images + ui-observations.json dans le même dossier. Usage :
//   node --env-file=../../.env shots-acceptance.mjs
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const EV = path.resolve('../../docs/evidence/innovations-acceptance');
const OUT = path.join(EV, 'captures');
fs.mkdirSync(OUT, { recursive: true });
const J = (n) => JSON.parse(fs.readFileSync(path.join(EV, `${n}.json`), 'utf-8'));
const a1 = J('A1'), t = J('T'), a6 = J('A6');
const step = (n) => t.data.etapes.find((s) => s.etape.startsWith(`${n}.`)).identifiant_de_preuve;
const repairId = step(1).split('=')[1];
const unitSerial = step(2).match(/série=(\S+)/)[1];
const proposalId = step(6).split('=')[1];
const obs = { run: t.run, ids: { repairId, unitSerial, proposalId, a1_simple: a1.data.simple.id, a1_multi: a1.data.multi.id, a6_dossier: a6.data.dossier_test.id }, observations: [] };
const note = (what, value) => { obs.observations.push({ what, value }); console.log('•', what, '→', JSON.stringify(value)); };

const pw = process.env.SEED_USER_PASSWORD;
const browser = await chromium.launch();
const kcLogin = async (page, user) => {
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(pw);
  await page.locator('#kc-login').click();
};
const shot = async (page, name, opts = {}) => { await page.waitForTimeout(900); await page.screenshot({ path: path.join(OUT, `${name}.png`), ...opts }); console.log('  capture', name); };

// ---- client ----------------------------------------------------------------------------------------------------------------------------
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto('http://localhost:8081/');
  await page.getByTestId('home-signin').click();
  await kcLogin(page, 'customer.a');
  await page.getByTestId('home-catalog').waitFor();
  await page.goto(`http://localhost:8081/repairs/${a1.data.multi.id}`);
  await page.getByTestId('repair-scope').waitFor({ timeout: 30000 });
  note('A1 client : dossier multi-pièces — bloc des pièces complémentaires', { extra: await page.getByTestId('repair-scope-extra').count(), coverage: await page.getByTestId('repair-scope-coverage').innerText().catch(() => null) });
  await shot(page, 'ui-A1-client-dossier-multipieces', { fullPage: true });
  await page.goto(`http://localhost:8081/repairs/${a1.data.simple.id}`);
  await page.getByTestId('repair-scope').waitFor({ timeout: 30000 });
  note('A1 client : dossier simple', { simple: await page.getByTestId('repair-scope-simple').count() });
  await shot(page, 'ui-A1-client-dossier-simple', { fullPage: true });
  await page.goto(`http://localhost:8081/repairs/${repairId}`);
  await page.getByTestId('repair-title').waitFor({ timeout: 30000 });
  await page.waitForTimeout(1200);
  note('A3 client : dossier du parcours transversal (proposition expliquée visible)', { title: await page.getByTestId('repair-title').innerText(), pourquoi: await page.locator('[data-testid^="proposal-why-"]').count() });
  const why = page.locator('[data-testid^="proposal-why-"]').first();
  if (await why.count()) await why.click().catch(() => {});
  await shot(page, 'ui-A3-client-proposition-expliquee', { fullPage: true });
  await page.goto('http://localhost:8081/repairs');
  await page.getByTestId('repair-form').waitFor({ timeout: 30000 });
  await page.waitForTimeout(1500);
  note('A4 client : rail « Pour votre atelier »', { rail: await page.getByTestId('workshop-rail').count(), items: await page.getByTestId('rail-item').count(), note: await page.getByTestId('rail-note').innerText().catch(() => null) });
  await shot(page, 'ui-A4-client-liste-et-rail', { fullPage: true });
  await ctx.close();

  const m = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const mp = await m.newPage();
  await mp.goto('http://localhost:8081/');
  await mp.getByTestId('home-signin').click();
  await kcLogin(mp, 'customer.a');
  await mp.getByTestId('home-catalog').waitFor();
  await mp.goto(`http://localhost:8081/repairs/${a1.data.multi.id}`);
  await mp.getByTestId('repair-scope').waitFor({ timeout: 30000 });
  await shot(mp, 'ui-A1-client-mobile-dossier-multipieces', { fullPage: true });
  await m.close();
}

// ---- back-office ------------------------------------------------------------------------------------------------------------------------
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto('http://localhost:8082/');
  await page.getByTestId('signin-button').click();
  await kcLogin(page, 'admin.demo');
  await page.getByTestId('app-shell').waitFor();
  await page.waitForTimeout(2500);
  await shot(page, 'ui-A3-admin-vue-ensemble', { fullPage: true });

  await page.goto(`http://localhost:8082/repairs?open=${repairId}`);
  await page.getByTestId('repair-detail').waitFor({ timeout: 30000 });
  note('A3 back-office : dossier ouvert par lien profond ?open=', { titre: await page.getByTestId('repair-detail-title').innerText() });
  await shot(page, 'ui-A3-admin-dossier', { fullPage: true });

  await page.goto('http://localhost:8082/logistics?section=units');
  await page.getByTestId('lsec-units').waitFor({ timeout: 30000 });
  await page.waitForTimeout(1500);
  const row = page.getByText(unitSerial).first();
  if (await row.count()) { await row.click(); await page.getByTestId('unit-detail').waitFor({ timeout: 15000 }); }
  note('A2 back-office : exemplaire du parcours', { serial: unitSerial, detail: await page.getByTestId('unit-detail').count(), history: await page.getByTestId('unit-history').innerText().catch(() => null) });
  await shot(page, 'ui-A2-admin-exemplaire-historique', { fullPage: true });

  await page.goto('http://localhost:8082/procurement');
  await page.getByTestId('purchase-plan').waitFor({ timeout: 30000 });
  await page.getByTestId('budget-input').fill('5000');
  await page.getByTestId('plan-compute').click();
  await page.getByTestId('plan-multi').click();
  await page.getByTestId('plan-unblocked').waitFor({ timeout: 30000 });
  note('A5 back-office : plan multi-pièces', { dossiers: await page.getByTestId('plan-unblocked').innerText(), note: await page.getByTestId('plan-multi-note').innerText().catch(() => null), dossier_transversal: await page.getByTestId(`plan-dossier-${repairId}`).innerText().catch(() => 'absent du détail') });
  await shot(page, 'ui-A5-admin-plan-multipieces', { fullPage: true });
  await page.getByTestId('demand-forecast').scrollIntoViewIfNeeded();
  await page.getByTestId('forecast-PUMP').waitFor({ timeout: 30000 });
  note('A8 back-office : prévision (valeur PUMP, avertissements)', { pump: await page.getByTestId('forecast-value-PUMP').innerText(), caveats: await page.getByTestId('forecast-caveats').innerText().catch(() => null) });
  await page.getByTestId('demand-forecast').screenshot({ path: path.join(OUT, 'ui-A8-admin-prevision.png') });

  // brouillon d'achat (A9) : ouverture par lien profond de l'assistant
  await page.goto(`http://localhost:8082/procurement?draft=${proposalId}`);
  await page.waitForTimeout(2500);
  note('A9 back-office : brouillon du parcours (lien ?draft=)', { detail: await page.getByTestId('proposal-detail').count(), statut: await page.getByTestId('proposal-status').innerText().catch(() => null), simule: await page.getByTestId('proposal-simulated').innerText().catch(() => null) });
  await shot(page, 'ui-A9-admin-brouillon', { fullPage: true });
  note('A9 back-office : couverture des dossiers dans le brouillon multi', { couverture: await page.getByTestId('proposal-coverage').innerText().catch(() => null), mode: await page.getByTestId('proposal-mode').innerText().catch(() => null),
    lignes: await page.getByTestId('proposal-line').allInnerTexts(), pieces_stock: await page.getByTestId('proposal-part-STOCK').count(), pieces_achat: await page.getByTestId('proposal-part-PURCHASE').count() });
  if (await page.getByTestId('proposal-detail').count()) await page.getByTestId('proposal-detail').screenshot({ path: path.join(OUT, 'ui-A9-admin-brouillon-couverture.png') });

  // assistant (A6)
  await page.goto('http://localhost:8082/assistant');
  await page.getByTestId('assistant-status').waitFor({ timeout: 30000 });
  note('A6 back-office : état des fournisseurs', { azure: await page.getByTestId('badge-azure').innerText(), local: await page.getByTestId('badge-local').innerText(), azure_detail: await page.getByTestId('azure-detail').innerText().catch(() => null) });
  await page.getByTestId('assistant-input').fill(`Quel est le statut du dossier ${repairId.slice(0, 8)} ? Donne le modèle d'équipement.`);
  await page.getByTestId('assistant-send').click();
  await page.getByTestId('msg-provider').waitFor({ timeout: 280000 });
  await page.waitForTimeout(1500);
  note('A6 interface : réponse sur un dossier réel', { provider: await page.getByTestId('msg-provider').innerText(), texte: (await page.getByTestId('msg-text').last().innerText()).slice(0, 400), sources: await page.getByTestId('source-api').allInnerTexts() });
  await shot(page, 'ui-A6-admin-assistant-dossier', { fullPage: true });

  let opened = null;
  for (let attempt = 1; attempt <= 2 && !opened; attempt++) {
    await page.goto('http://localhost:8082/assistant');
    await page.getByTestId('assistant-status').waitFor({ timeout: 30000 });
    await page.getByTestId('assistant-input').fill(`Ouvre le dossier ${repairId}`);
    await page.getByTestId('assistant-send').click();
    const reply = await page.getByTestId('msg-provider').waitFor({ timeout: 200000 }).then(() => true).catch(() => false);
    await page.waitForTimeout(4000);
    const url = page.url();
    const states = await page.getByTestId('ui-action-state').allInnerTexts().catch(() => []);
    note(`A6 interface : demande « Ouvre le dossier … » (essai ${attempt})`, { reponse_recue: reply, url_apres_reponse: url, etats_des_actions: states, texte: await page.getByTestId('msg-text').last().innerText().catch(() => null) });
    if (/repairs/.test(url) && url.includes(repairId.slice(0, 8))) opened = url;
    await shot(page, `ui-A6-admin-assistant-ouvrir-dossier-essai${attempt}`, { fullPage: true });
  }
  // vue filtrée : adresse et filtres EFFECTIFS après « Affiche les commandes en échec aujourd'hui »
  await page.goto('http://localhost:8082/assistant');
  await page.getByTestId('assistant-status').waitFor({ timeout: 30000 });
  const ordersReq = page.waitForResponse((r) => r.url().includes('/v1/orders') && r.url().includes('status=PAYMENT_FAILED') && r.url().includes('from='), { timeout: 200000 });
  await page.getByTestId('assistant-input').fill("Affiche les commandes en échec aujourd'hui");
  await page.getByTestId('assistant-send').click();
  const resp = await ordersReq;
  await page.waitForTimeout(2500);
  note("A6 interface : « Affiche les commandes en échec aujourd'hui »", { url: page.url(), requete_api: new URL(resp.url()).pathname + new URL(resp.url()).search, statut_actif: await page.getByTestId('status-PAYMENT_FAILED').getAttribute('aria-pressed'), periode_active: await page.getByTestId('period-today').getAttribute('aria-pressed') });
  await shot(page, 'ui-A6-admin-vue-filtree-commandes', { fullPage: true });
  note('A6 interface : le dossier a-t-il réellement été ouvert par l\'action ?', { ouvert: !!opened, url: opened });
  await ctx.close();
}

fs.writeFileSync(path.join(EV, 'ui-observations.json'), JSON.stringify(obs, null, 2), 'utf-8');
await browser.close();
