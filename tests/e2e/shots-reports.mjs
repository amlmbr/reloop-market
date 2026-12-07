// Captures de la page Rapports (administrateur, rapport 30 jours généré) : node --env-file=../../.env shots-reports.mjs <dossier> [largeurs]
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const OUT = path.resolve(process.argv[2] ?? '../../docs/evidence/phase2-20261124/captures');
const WIDTHS = (process.argv[3] ?? '1440,390').split(',').map(Number);
fs.mkdirSync(OUT, { recursive: true });
const pw = process.env.SEED_USER_PASSWORD;
if (!pw) throw new Error('SEED_USER_PASSWORD absent');
const b = await chromium.launch();
for (const w of WIDTHS) {
  const ctx = await b.newContext({ viewport: { width: w, height: w >= 1440 ? 1000 : 844 }, baseURL: 'http://localhost:8082' });
  const p = await ctx.newPage();
  await p.goto('/'); await p.getByTestId('signin-button').click();
  await p.locator('#username').fill('admin.demo'); await p.locator('#password').fill(pw); await p.locator('#kc-login').click();
  await p.getByTestId('app-shell').waitFor();
  await p.goto('/reports'); await p.getByTestId('report-form').waitFor();
  await p.getByTestId('kind-on_demand').click(); await p.getByTestId('period-30d').click();
  await p.getByTestId('report-generate').click();
  await p.getByTestId('report-view').waitFor({ timeout: 60000 });
  await p.waitForTimeout(800);
  await p.screenshot({ path: path.join(OUT, `rapport-admin-${w}.png`), fullPage: true });
  console.log('capture', w);
  await ctx.close();
}
await b.close();
