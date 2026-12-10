/**
 * Refonte de « Mes réparations » (client) : formulaire en trois étapes, récapitulatif, règles des pièces complémentaires, erreurs ramenées au champ,
 * chargement lié à la requête réelle, réduction des animations, clavier et lecteur d'écran, rendu à 1440 px et 390 px.
 * Les captures de référence sont écrites dans docs/evidence/repairs-redesign/ (régénérées à chaque exécution).
 */
import { expect, test, type Page } from '@playwright/test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import { clippedElements, helper, login } from '../support.ts';

const here = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(here, '..', '..', '..', 'docs', 'evidence', 'repairs-redesign');
fs.mkdirSync(SHOTS, { recursive: true });
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`) });

type Setup = { model: string };
const setup = () => helper('repairs-setup') as unknown as Setup;
const CORS = { 'access-control-allow-origin': 'http://localhost:8081' };
const isCreate = (r: { method(): string; url(): string }) => r.method() === 'POST' && /\/v1\/repairs$/.test(r.url());

async function openRepairs(page: Page) {
  await login(page);
  await page.getByTestId('tab-home').click();
  await page.locator('[data-testid="home-repairs"]:visible').click();
  await expect(page.getByTestId('repair-form')).toBeVisible();
}
const model = (page: Page, m: string) => page.getByRole('radio', { name: `Modèle ${m}` });
const next = (page: Page) => page.getByTestId('rf-next').click();
const category = (page: Page, c: string) => page.getByTestId(`rf-category-${c}`);
async function chooseModelAndNext(page: Page, m: string) { await model(page, m).click(); await next(page); await expect(page.getByTestId('rf-step-panel-2')).toBeVisible(); }
async function addExtras(page: Page, ...cats: string[]) {
  if (!(await page.getByTestId('rf-extra-picker').isVisible())) await page.getByTestId('rf-extra-add').click();
  for (const c of cats) await page.getByTestId(`rf-extra-${c}`).click();
}
async function toDetails(page: Page) { await next(page); await expect(page.getByTestId('rf-step-panel-3')).toBeVisible(); }

test.describe('Nouvelle demande : bureau (1440 px)', () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test('dossier simple : trois étapes, « Peu importe », récapitulatif à droite, requête sans complémentaires', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await expect(page.getByTestId('sidebar')).toBeVisible();                                              // la barre latérale reste à gauche
    const form = await page.getByTestId('rf-step-panel-1').boundingBox();
    const side = await page.getByTestId('rf-side').boundingBox();
    expect(side!.x).toBeGreaterThan(form!.x + form!.width - 1);                                           // récapitulatif À DROITE du formulaire
    await expect(page.getByTestId('rf-summary-model')).toHaveText('À choisir');
    await shot(page, 'desktop-1-equipement');

    await next(page);                                                                                     // sans modèle : refus local, on reste à l'étape 1
    await expect(page.getByTestId('rf-problems')).toContainText('modèle');
    await expect(page.getByTestId('rf-step-panel-1')).toBeVisible();

    await model(page, s.model).click();
    await expect(model(page, s.model)).toHaveAttribute('aria-checked', 'true');
    await expect(page.getByTestId('rf-summary-model')).toHaveText(s.model);
    await page.getByTestId('rf-serial').fill('SN-E2E-0042');                                              // champ facultatif conservé
    await next(page);

    await expect(page.getByTestId('rf-extra')).toHaveCount(0);                                            // pas de complémentaire sans principale
    await expect(page.getByTestId('rf-extra-locked')).toBeVisible();
    await expect(category(page, 'any')).toHaveAttribute('aria-checked', 'true');                         // « Peu importe » par défaut
    await expect(page.getByTestId('rf-summary-count')).toHaveText('Toutes catégories');
    await shot(page, 'desktop-2-pieces-simple');
    await toDetails(page);

    await page.getByTestId('rf-symptom').fill('Panne de pression, dossier simple');
    await expect(page.getByTestId('rf-summary-symptom')).toContainText('dossier simple');
    await expect(page.getByTestId('rf-recap')).toHaveCount(0);                                            // bureau : le récapitulatif est le panneau de droite
    await shot(page, 'desktop-3-details-simple');
    const req = page.waitForRequest(isCreate);
    await page.getByTestId('rf-submit').click();
    const body = (await req).postDataJSON();
    expect(body).toMatchObject({ equipment_model: s.model, equipment_serial: 'SN-E2E-0042', symptom: 'Panne de pression, dossier simple' });
    expect(body.category).toBeUndefined();
    expect(body.additional_categories).toBeUndefined();

    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
    await expect(page.getByTestId('repair-scope-main')).toContainText('toutes catégories');
    await expect(page.getByTestId('repair-scope-outcome')).toContainText('Résultat');
    await expect(page.getByTestId('repair-scope-simple')).toBeVisible();                                  // demande simple : aucun bloc « plan d'achats »
    await expect(page.getByTestId('repair-scope-extra')).toHaveCount(0);
    await shot(page, 'desktop-4-resultat-simple');
  });

  test('dossier multi-pièces : puces supprimables, limite de trois, récapitulatif mis à jour, résultat en deux blocs distincts', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await chooseModelAndNext(page, s.model);
    await category(page, 'PUMP').click();
    await expect(category(page, 'PUMP')).toHaveAttribute('aria-checked', 'true');
    await expect(page.getByTestId('rf-category-PUMP-check')).toBeVisible();                              // coche de sélection
    await expect(page.getByTestId('rf-extra')).toBeVisible();
    await expect(page.getByTestId('rf-extra-limit')).toContainText('Jusqu’à 3 catégories');
    await expect(page.getByTestId('rf-extra-count')).toHaveText('0 sur 3');
    await page.getByTestId('rf-extra-add').click();
    await expect(page.getByTestId('rf-extra-PUMP')).toHaveCount(0);                                       // la principale n'est jamais proposée en doublon
    await page.getByTestId('rf-extra-SENSOR').click();
    await page.getByTestId('rf-extra-ELECTRONIC_BOARD').click();
    await expect(page.getByTestId('rf-chip-SENSOR')).toBeVisible();
    await expect(page.getByTestId('rf-extra-count')).toHaveText('2 sur 3');
    await expect(page.getByTestId('rf-summary-count')).toHaveText('3 catégories');                        // principale + 2 complémentaires
    await expect(page.getByTestId('rf-summary-extra')).toContainText('Capteurs');
    await expect(page.getByTestId('rf-summary-extra')).toContainText('Cartes électroniques');
    await page.getByTestId('rf-extra-MOTOR').click();                                                     // 3e complémentaire : limite atteinte
    await expect(page.getByTestId('rf-extra-count')).toHaveText('3 sur 3');
    await expect(page.getByTestId('rf-extra-full')).toBeVisible();
    await expect(page.getByTestId('rf-extra-ACCESSORY')).toBeDisabled();                                  // une 4e est refusée
    await expect(page.getByTestId('rf-summary-count')).toHaveText('4 catégories');
    await page.getByTestId('rf-chip-MOTOR').click();                                                      // retrait par la puce
    await expect(page.getByTestId('rf-chip-MOTOR')).toHaveCount(0);
    await expect(page.getByTestId('rf-extra-count')).toHaveText('2 sur 3');
    await expect(page.getByTestId('rf-summary-count')).toHaveText('3 catégories');
    await expect(page.getByTestId('rf-summary-extra')).not.toContainText('Moteurs');
    await page.getByTestId('rf-extra-add').click();                                                       // « Terminé » replie la liste
    await shot(page, 'desktop-2-pieces-multi');

    await toDetails(page);
    await page.getByTestId('rf-symptom').fill('Pompe, capteur et carte à remplacer');
    await page.getByTestId('rf-budget').fill('800');
    await expect(page.getByTestId('rf-summary-budget')).toContainText('800,00');
    // besoin complété : quantité, urgence, échéance, documents (références seulement)
    await page.getByTestId('rf-quantity').fill('0');
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('rf-error-quantity')).toContainText('1 à 20');                          // quantité invalide : refusée avant l'envoi, au bon champ
    await page.getByTestId('rf-quantity').fill('2');
    await page.getByTestId('rf-urgency-HIGH').click();
    await page.getByTestId('rf-due').fill('2020-01-01');
    await page.getByTestId('rf-doc-name').fill('Photo de la plaque');
    await page.getByTestId('rf-doc-url').fill('http://non-https.test/p.jpg');
    await expect(page.getByTestId('rf-error-doc')).toContainText('https');
    await expect(page.getByTestId('rf-doc-add')).toBeDisabled();
    await page.getByTestId('rf-doc-url').fill('https://exemple.test/plaque.jpg');
    await page.getByTestId('rf-doc-add').click();
    await expect(page.getByTestId('rf-doc-0')).toContainText('Photo de la plaque');
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('rf-error-dueDate')).toContainText('passé');                           // l'échéance passée est refusée AVANT l'envoi, au bon champ
    await page.getByTestId('rf-due').fill('2099-12-31');
    await expect(page.getByTestId('rf-summary-planning')).toContainText('2 × · Haute · 2099-12-31 · 1 document');
    await shot(page, 'desktop-3-details-multi');
    const req = page.waitForRequest(isCreate);
    await page.getByTestId('rf-submit').click();
    const body = (await req).postDataJSON();
    expect(body).toMatchObject({ category: 'PUMP', additional_categories: ['SENSOR', 'ELECTRONIC_BOARD'], budget_cents: 80000, quantity: 2, urgency: 'HIGH', due_date: '2099-12-31',
      documents: [{ name: 'Photo de la plaque', kind: 'PHOTO', url: 'https://exemple.test/plaque.jpg' }] });

    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
    await expect(page.getByTestId('repair-scope-main')).toContainText('Pompes');                          // bloc 1 : recherche de la pièce principale
    await expect(page.getByTestId('repair-scope-main')).toContainText('recherche dans le catalogue');
    await expect(page.getByTestId('repair-scope-extra')).toContainText('recherchée et réservée comme la pièce principale');   // chaque besoin suit le même parcours
    await expect(page.getByTestId('repair-extra-parts')).toContainText('Capteurs');
    await expect(page.getByTestId('repair-extra-parts')).toContainText('Cartes électroniques');
    await expect(page.getByTestId('repair-planning')).toContainText('Quantité 2 par pièce · urgence Haute · échéance 2099-12-31 · 1 document joint');
    await expect(page.getByTestId('repair-scope-coverage')).toContainText('Couverture partielle');         // aucune pièce réservée : le dossier n'est pas « couvert »
    await shot(page, 'desktop-4-resultat-multi');
  });

  test('règles : complémentaires verrouillées sans principale ; « Peu importe » les efface ; la principale n’est jamais en doublon', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await chooseModelAndNext(page, s.model);
    await category(page, 'PUMP').click();
    await addExtras(page, 'SENSOR', 'MOTOR');
    await expect(page.getByTestId('rf-chip-MOTOR')).toBeVisible();
    await category(page, 'MOTOR').click();                                                                // une complémentaire devient principale : retirée de la liste
    await expect(page.getByTestId('rf-chip-MOTOR')).toHaveCount(0);
    await expect(page.getByTestId('rf-chip-SENSOR')).toBeVisible();
    await expect(page.getByTestId('rf-summary-main')).toContainText('Moteurs');
    await category(page, 'any').click();                                                                  // « Peu importe » n'existe que sans complémentaires : elles sont effacées
    await expect(page.getByTestId('rf-chip-SENSOR')).toHaveCount(0);
    await expect(page.getByTestId('rf-extra')).toHaveCount(0);
    await expect(page.getByTestId('rf-summary-extra')).toContainText('Aucune');
  });

  test('Retour, Continuer et pastilles conservent la saisie', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await model(page, s.model).click();
    await page.getByTestId('rf-serial').fill('SN-CONSERVE');
    await next(page);
    await category(page, 'MOTOR').click();
    await addExtras(page, 'SENSOR');
    await toDetails(page);
    await page.getByTestId('rf-symptom').fill('Texte à conserver');
    await page.getByTestId('rf-budget').fill('123');
    await page.getByTestId('rf-back').click();
    await expect(page.getByTestId('rf-step-panel-2')).toBeVisible();
    await expect(category(page, 'MOTOR')).toHaveAttribute('aria-checked', 'true');
    await expect(page.getByTestId('rf-chip-SENSOR')).toBeVisible();
    await page.getByTestId('rf-back').click();
    await expect(page.getByTestId('rf-serial')).toHaveValue('SN-CONSERVE');
    await expect(model(page, s.model)).toHaveAttribute('aria-checked', 'true');
    await page.getByTestId('rf-step-3').click();                                                          // la pastille d'étape 3 est accessible (étapes précédentes valides)
    await expect(page.getByTestId('rf-symptom')).toHaveValue('Texte à conserver');
    await expect(page.getByTestId('rf-budget')).toHaveValue('123');
  });

  test('refus du serveur : retour à l’étape et au champ concernés, saisie conservée, correction puis succès', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await chooseModelAndNext(page, s.model);
    await category(page, 'PUMP').click();
    await addExtras(page, 'SENSOR');
    await toDetails(page);
    await page.getByTestId('rf-symptom').fill('Refus serveur simulé');
    await page.route('**/v1/repairs', (r) => (isCreate(r.request())
      ? r.fulfill({ status: 422, headers: CORS, contentType: 'application/problem+json', body: JSON.stringify({ status: 422, code: 'VALIDATION_ERROR', title: 'requête invalide', detail: 'body: Value error, des pièces complémentaires exigent une catégorie principale', correlation_id: 'e2e-422' }) })
      : r.fallback()));
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('rf-step-panel-2')).toBeVisible();                                      // ramené à l'étape des pièces
    await expect(page.getByTestId('rf-error-extra')).toContainText('pièce principale');
    await expect(page.getByTestId('rf-problems')).toBeVisible();
    await expect(page.getByTestId('rf-chip-SENSOR')).toBeVisible();                                       // rien n'est perdu
    await expect.poll(() => page.evaluate(() => document.activeElement?.textContent ?? '')).toContain('Pièces complémentaires');   // le focus est sur la section fautive
    await shot(page, 'desktop-erreur-serveur-champ');
    await page.unroute('**/v1/repairs');
    await toDetails(page);
    await expect(page.getByTestId('rf-symptom')).toHaveValue('Refus serveur simulé');
    await page.getByTestId('rf-submit').click();                                                          // même clé d'idempotence : une seule demande créée
    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
    await expect(page.getByTestId('repair-extra-parts')).toContainText('Capteurs');
  });

  test('indisponibilité du service : message sur la dernière étape, saisie conservée, nouvelle tentative réussie', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await chooseModelAndNext(page, s.model);
    await toDetails(page);
    await page.getByTestId('rf-symptom').fill('Service indisponible simulé');
    await page.route('**/v1/repairs', (r) => (isCreate(r.request())
      ? r.fulfill({ status: 503, headers: CORS, contentType: 'application/problem+json', body: JSON.stringify({ status: 503, code: 'UPSTREAM_UNAVAILABLE', title: 'Service Unavailable', correlation_id: 'e2e-503' }) })
      : r.fallback()));
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('rf-error')).toContainText('momentanément indisponible');
    await expect(page.getByTestId('rf-symptom')).toHaveValue('Service indisponible simulé');
    await page.unroute('**/v1/repairs');
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
  });

  test('chargement lié à la requête réelle : état « recherche en cours » tant que POST /v1/repairs n’a pas répondu', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await chooseModelAndNext(page, s.model);
    await toDetails(page);
    await page.getByTestId('rf-symptom').fill('Mesure du chargement');
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => { release = r; });
    await page.route('**/v1/repairs', async (r) => { if (isCreate(r.request())) { await gate; await r.continue(); } else await r.fallback(); });
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('rf-searching')).toBeVisible();
    await expect(page.getByTestId('rf-submit')).toHaveAttribute('aria-busy', 'true');
    await expect(page.getByTestId('rf-symptom')).toHaveAttribute('readonly', '');                          // saisie figée pendant la requête
    await expect(page.getByTestId('rf-back')).toBeDisabled();
    await shot(page, 'desktop-3-recherche-en-cours');
    release();                                                                                            // la VRAIE requête part : la passerelle et le service répondent
    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
    await expect(page.getByTestId('repair').getByTestId(/repair-status-/).first()).toBeVisible();        // résultat réel : propositions, absence de correspondance…
  });

  test('clavier et lecteur d’écran : rôles, noms, état coché, activation Espace / Entrée, étape courante annoncée', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await expect(page.getByRole('navigation', { name: 'Étapes de la demande' })).toBeVisible();
    await expect(page.getByTestId('rf-step-1')).toHaveAttribute('aria-current', 'step');
    await expect(page.getByTestId('rf-step-1')).toHaveAttribute('aria-label', /Étape 1 sur 3 : Équipement, étape en cours/);
    await expect(page.getByRole('radiogroup', { name: "Modèle de l'équipement" })).toBeVisible();
    await page.getByTestId('rf-model-0').focus();
    await page.keyboard.press('Space');                                                                   // Espace sélectionne la carte
    await expect(page.getByTestId('rf-model-0')).toHaveAttribute('aria-checked', 'true');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');                                                                     // la carte suivante, puis… on revient aux champs : on teste surtout l'activation
    await page.getByTestId('rf-next').focus();
    await page.keyboard.press('Enter');                                                                   // Entrée active « Continuer »
    await expect(page.getByTestId('rf-step-panel-2')).toBeVisible();
    await expect(page.getByTestId('rf-step-2')).toHaveAttribute('aria-current', 'step');
    await expect.poll(() => page.evaluate(() => document.activeElement?.textContent ?? '')).toContain('Pièce principale');   // le focus suit l'étape
    await expect(page.getByRole('radio', { name: 'Pompes', exact: true })).toBeVisible();
    await page.getByRole('radio', { name: 'Pompes', exact: true }).focus();
    await page.keyboard.press('Enter');                                                                   // Entrée sélectionne aussi
    await expect(page.getByRole('radio', { name: 'Pompes', exact: true })).toHaveAttribute('aria-checked', 'true');
    await page.getByTestId('rf-extra-add').focus();
    await page.keyboard.press('Enter');
    await expect(page.getByTestId('rf-extra-add')).toHaveAccessibleName('Fermer la liste des pièces complémentaires');
    await page.getByRole('checkbox', { name: 'Pièce complémentaire Capteurs' }).focus();
    await page.keyboard.press('Space');
    await expect(page.getByRole('checkbox', { name: 'Pièce complémentaire Capteurs' })).toHaveAttribute('aria-checked', 'true');
    await page.getByRole('button', { name: 'Retirer Capteurs' }).focus();
    await page.keyboard.press('Enter');                                                                   // la puce se retire au clavier
    await expect(page.getByRole('button', { name: 'Retirer Capteurs' })).toHaveCount(0);
    expect(s.model).toBeTruthy();
  });

  test('réduction des animations : fondu et déplacement entre étapes seulement si l’utilisateur ne les réduit pas', async ({ page, browser }) => {
    const s = setup();
    const sample = async (p: Page) => {
      await p.evaluate(() => {
        const w = window as unknown as { __ops: number[]; __x: number[] };
        w.__ops = []; w.__x = [];
        const t0 = performance.now();
        const tick = () => {
          const el = document.querySelector('[data-testid^="rf-step-panel-"]') as HTMLElement | null;
          if (el) { w.__ops.push(parseFloat(getComputedStyle(el).opacity)); const m = getComputedStyle(el).transform; w.__x.push(m && m !== 'none' ? Math.abs(new DOMMatrix(m).m41) : 0); }
          if (performance.now() - t0 < 700) requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      });
      await next(p);
      await expect(p.getByTestId('rf-step-panel-2')).toBeVisible();
      await p.waitForTimeout(700);
      return p.evaluate(() => { const w = window as unknown as { __ops: number[]; __x: number[] }; return { minOpacity: Math.min(...w.__ops), maxShift: Math.max(...w.__x), last: w.__ops[w.__ops.length - 1] }; });
    };
    await openRepairs(page);
    await model(page, s.model).click();
    const normal = await sample(page);
    expect(normal.minOpacity).toBeLessThan(0.95);                                                         // un fondu a bien lieu…
    expect(normal.maxShift).toBeGreaterThan(0);                                                           // …avec un léger déplacement
    expect(normal.last).toBe(1);

    const ctx = await browser.newContext({ baseURL: 'http://localhost:8081', viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
    const reduced = await ctx.newPage();
    await openRepairs(reduced);
    await model(reduced, s.model).click();
    const r = await sample(reduced);
    expect(r.minOpacity).toBe(1);                                                                         // aucune animation : le contenu apparaît d'un coup
    expect(r.maxShift).toBe(0);
    await ctx.close();
  });
});

test.describe('Nouvelle demande : téléphone (390 px)', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('burger en haut, navigation en bas, récapitulatif replié, bouton principal au-dessus de la navigation, pas de débordement', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await expect(page.getByTestId('burger')).toBeVisible();
    await expect(page.getByTestId('bottom-bar')).toBeVisible();
    await expect(page.getByTestId('sidebar')).toHaveCount(0);
    await expect(page.getByTestId('rf-side')).toHaveCount(0);                                             // pas de panneau latéral : récapitulatif replié
    await expect(page.getByTestId('rf-summary-toggle')).toContainText('Votre demande');
    await shot(page, 'mobile-1-equipement');
    expect(await clippedElements(page)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

    const footer = (await page.getByTestId('rf-footer').boundingBox())!;
    const bar = (await page.getByTestId('bottom-bar').boundingBox())!;
    expect(footer.y + footer.height).toBeLessThanOrEqual(bar.y + 1);                                      // le bouton principal est AU-DESSUS de la navigation
    expect(footer.y).toBeGreaterThan(400);                                                                // collé en bas de l'écran alors que le formulaire est plus long

    await chooseModelAndNext(page, s.model);
    await category(page, 'PUMP').click();
    await addExtras(page, 'SENSOR', 'ELECTRONIC_BOARD');
    await page.getByTestId('rf-extra-add').click();
    await expect(page.getByTestId('rf-summary-toggle')).toContainText('3 catégories');
    await shot(page, 'mobile-2-pieces-multi');
    expect(await clippedElements(page)).toEqual([]);

    await toDetails(page);
    await page.getByTestId('rf-symptom').fill('Pompe, capteur et carte : dossier multi-pièces sur téléphone');
    await page.getByTestId('rf-budget').fill('450');
    await expect(page.getByTestId('rf-recap')).toBeVisible();                                             // récapitulatif regroupé dans l'étape Détails
    await expect(page.getByTestId('rf-recap-summary-count')).toHaveText('3 catégories');
    await shot(page, 'mobile-3-details');
    expect(await clippedElements(page)).toEqual([]);

    await page.getByTestId('rf-summary-toggle').click();                                                  // récapitulatif : feuille qui monte, focus à l'intérieur
    await expect(page.getByTestId('rf-summary-sheet')).toBeVisible();
    await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest('[data-testid="rf-summary-sheet"]'))).toBe(true);
    await expect(page.getByTestId('rf-sheet-summary-count')).toHaveText('3 catégories');
    await shot(page, 'mobile-4-recapitulatif-ouvert');
    await page.keyboard.press('Escape');                                                                  // Échap ferme ; le focus revient au déclencheur
    await expect(page.getByTestId('rf-summary-sheet')).toHaveCount(0);
    await expect.poll(() => page.evaluate(() => (document.activeElement as HTMLElement | null)?.dataset?.testid)).toBe('rf-summary-toggle');

    const req = page.waitForRequest(isCreate);
    await page.getByTestId('rf-submit').click();
    expect((await req).postDataJSON()).toMatchObject({ category: 'PUMP', additional_categories: ['SENSOR', 'ELECTRONIC_BOARD'], budget_cents: 45000 });
    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
    await expect(page.getByTestId('repair-scope-extra')).toBeVisible();
    await shot(page, 'mobile-5-resultat-multi');
    expect(await clippedElements(page)).toEqual([]);
  });

  test('menu burger : tiroir qui glisse, focus à l’intérieur, retour au bouton à la fermeture', async ({ page }) => {
    await openRepairs(page);
    await page.getByTestId('burger').click();
    await expect(page.getByTestId('drawer')).toBeVisible();
    await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest('[data-testid="drawer"]'))).toBe(true);
    await page.waitForTimeout(450);                                                                       // fin du glissement avant la capture
    await shot(page, 'mobile-burger-ouvert');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('drawer')).toHaveCount(0);
    await expect.poll(() => page.evaluate(() => (document.activeElement as HTMLElement | null)?.dataset?.testid)).toBe('burger');
  });

  test('dossier simple sur téléphone : « Peu importe », recherche, résultat', async ({ page }) => {
    const s = setup();
    await openRepairs(page);
    await chooseModelAndNext(page, s.model);
    await expect(category(page, 'any')).toHaveAttribute('aria-checked', 'true');
    await toDetails(page);
    await page.getByTestId('rf-symptom').fill('Dossier simple sur téléphone');
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
    await expect(page.getByTestId('repair-scope-simple')).toBeVisible();
    await shot(page, 'mobile-5-resultat-simple');
  });
});
