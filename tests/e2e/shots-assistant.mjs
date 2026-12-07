// Captures de l'assistant client : panneau ouvert depuis le catalogue (état de départ), réponse « mes commandes » avec action à confirmer.
//   node --env-file=../../.env shots-assistant.mjs <dossier-de-sortie> [largeurs]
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
  const ctx = await b.newContext({ viewport: { width: w, height: w >= 1440 ? 900 : 844 }, baseURL: 'http://localhost:8081' });
  const p = await ctx.newPage();
  await p.goto('/'); await p.getByTestId('home-signin').click();
  await p.locator('#username').fill('customer.a'); await p.locator('#password').fill(pw); await p.locator('#kc-login').click();
  await p.getByTestId('home-catalog').waitFor();
  await p.goto('/catalog'); await p.getByTestId('catalog-count').waitFor();
  await p.getByTestId('ask-assistant-catalog').click();
  await p.waitForTimeout(900);
  await p.screenshot({ path: path.join(OUT, `assistant-client-depart-${w}.png`) });
  await p.getByTestId('assistant-input').fill('Où en est ma commande ?');
  await p.getByTestId('assistant-send').click();
  await p.getByTestId('assistant-text').waitFor({ timeout: 60000 });
  await p.waitForTimeout(900);
  await p.screenshot({ path: path.join(OUT, `assistant-client-reponse-${w}.png`) });
  console.log('capture', w);
  await ctx.close();
}
await b.close();
