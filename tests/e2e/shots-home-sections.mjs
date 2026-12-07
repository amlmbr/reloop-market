// Captures des sections de l'accueil (déconnecté puis connecté) : le script shots-design ne prend que le haut de page.
//   node --env-file=../../.env shots-home-sections.mjs <dossier> [largeurs]
import { chromium } from '@playwright/test';
import fs from 'node:fs'; import path from 'node:path';
const OUT = path.resolve(process.argv[2]); const WIDTHS = (process.argv[3] ?? '1440,390').split(',').map(Number);
fs.mkdirSync(OUT, { recursive: true });
const b = await chromium.launch();
for (const w of WIDTHS) {
  const p = await b.newPage({ viewport: { width: w, height: w >= 1440 ? 900 : 844 } });
  await p.goto('http://localhost:8081/'); await p.waitForSelector('[data-testid=home]'); await p.waitForTimeout(1500);
  for (const id of ['home-video-zone', 'home-sectors', 'trust-strip']) {
    await p.getByTestId(id).scrollIntoViewIfNeeded(); await p.waitForTimeout(700);
    await p.screenshot({ path: path.join(OUT, `boutique-accueil-${id}-${w}.png`) }); console.log('capture', id, w);
  }
  await p.close();
}
await b.close();
