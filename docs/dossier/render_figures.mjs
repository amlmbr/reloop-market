// Rend chaque figure SVG du dossier en PNG avec Chromium (Playwright). Lancé par build_figures.py depuis tests/e2e.
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const dir = path.join(path.dirname(fileURLToPath(import.meta.url)), 'figures');
const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 2 });
for (const f of fs.readdirSync(dir).filter((n) => n.endsWith('.svg'))) {
  const svg = fs.readFileSync(path.join(dir, f), 'utf8');
  const m = svg.match(/width="(\d+)" height="(\d+)"/);
  await page.setViewportSize({ width: Number(m[1]), height: Number(m[2]) });
  await page.setContent(`<body style="margin:0">${svg}</body>`);
  await page.screenshot({ path: path.join(dir, f.replace('.svg', '.png')) });
}
await browser.close();
console.log('figures rendues :', fs.readdirSync(dir).filter((n) => n.endsWith('.png')).join(', '));
