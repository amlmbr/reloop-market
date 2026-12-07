// Captures de l'écran Réceptions (document collé, analysé, NON appliqué) : node --env-file=../../.env shots-receipts.mjs <dossier> [largeurs]
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const OUT = path.resolve(process.argv[2] ?? '../../docs/evidence/phase2-20261124/captures');
const WIDTHS = (process.argv[3] ?? '1440,390').split(',').map(Number);
fs.mkdirSync(OUT, { recursive: true });
const pw = process.env.SEED_USER_PASSWORD;
if (!pw) throw new Error('SEED_USER_PASSWORD absent');
const data = { ok: 1031 };            // référence du jeu de démonstration (automobile) ; rien n'est appliqué dans cette capture
const b = await chromium.launch();
for (const w of WIDTHS) {
  const ctx = await b.newContext({ viewport: { width: w, height: w >= 1440 ? 1000 : 844 }, baseURL: 'http://localhost:8082' });
  const p = await ctx.newPage();
  await p.goto('/'); await p.getByTestId('signin-button').click();
  await p.locator('#username').fill('logistics.demo'); await p.locator('#password').fill(pw); await p.locator('#kc-login').click();
  await p.getByTestId('app-shell').waitFor();
  await p.goto('/receipts'); await p.getByTestId('receipt-form').waitFor();
  const ref = `BR-SHOT-${w}-${Date.now().toString(36).toUpperCase()}`;
  const doc = ['receipt_ref;line_ref;product_id;warehouse;quantity;unit;serial_number;qc_state;origin', `${ref};A1;${data.ok};3;4;unité;;PASSED;Fournisseur capture`, `${ref};A2;${data.ok};3;2;kg;;PASSED;Fournisseur capture`, `${ref};A3;${data.ok};3;1;unité;SN-${ref};;Fournisseur capture`].join('\n');
  await p.getByTestId('receipt-text').fill(doc);
  await p.getByTestId('receipt-submit').click();
  await p.getByTestId('receipt-detail').waitFor({ timeout: 60000 });
  await p.waitForTimeout(800);
  await p.screenshot({ path: path.join(OUT, `receptions-analyse-${w}.png`), fullPage: true });
  console.log('capture', w);
  await ctx.close();
}
await b.close();
