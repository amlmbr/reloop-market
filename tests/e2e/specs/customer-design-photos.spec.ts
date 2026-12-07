/**
 * Refonte visuelle (accueil, cartes, fiche) : photographies réelles et effets.
 * Vérifie ce qui est vérifiable en navigateur : variantes d'image déclarées, absence de substitut quand le fichier ne charge pas, effets neutralisés en contraste forcé,
 * aucune violation axe (WCAG A/AA, sous-ensemble automatisable) sur l'accueil. Ne remplace ni un test lecteur d'écran ni un test sur appareil natif.
 */
import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import { login } from '../support';
const require = createRequire(import.meta.url);

test.describe('refonte : photographies et effets', () => {
  test('accueil : photo d\'ouverture avec variantes AVIF/WebP/JPEG, dimensions réservées, ratio conservé, chargée en priorité', async ({ page }) => {
    await page.goto('/');
    const hero = page.getByTestId('hero-photo');
    await expect(hero.getByRole('img').first()).toBeVisible();
    const m = await hero.evaluate((el) => {
      const img = el.querySelector('img')!; const types = Array.from(el.querySelectorAll('source')).map((s) => s.getAttribute('type'));
      return { types, w: img.getAttribute('width'), h: img.getAttribute('height'), loading: img.getAttribute('loading'), fit: getComputedStyle(img).objectFit, natural: img.naturalWidth > 0 };
    });
    expect(m.types).toEqual(expect.arrayContaining(['image/avif', 'image/webp']));
    expect(Number(m.w) > 0 && Number(m.h) > 0).toBe(true);
    expect(m.loading).toBe('eager');                // image de premier écran : jamais différée
    expect(m.fit).toBe('contain');                  // jamais rognée ni déformée
    expect(m.natural).toBe(true);
  });

  test('fichier image indisponible : « Photo indisponible » s\'affiche, jamais l\'image d\'une autre référence ni une illustration', async ({ page }) => {
    await page.route('**/photos/**', (r) => r.abort());
    await page.goto('/');
    await expect(page.getByTestId('hero-photo').getByText('Photo indisponible').first()).toBeVisible();
    await expect(page.getByTestId('home-sector-photo-AUTOMOTIVE').getByText('Photo indisponible').first()).toBeVisible();
  });

  test('contraste forcé : reflets et trame supprimés, verre opaque, texte toujours lisible', async ({ browser }) => {
    const ctx = await browser.newContext({ forcedColors: 'active', baseURL: 'http://localhost:8081' });
    const page = await ctx.newPage();
    await page.goto('/');
    await expect(page.getByTestId('home')).toBeVisible();
    const r = await page.evaluate(() => {
      const c = document.querySelector('[data-effect="caustics"]'); const b = document.querySelector('[data-effect="blueprint"]'); const g = document.querySelector('[data-effect="fluted-glass"]');
      return { caustics: c ? getComputedStyle(c).display : 'absent', blueprint: b ? getComputedStyle(b).backgroundImage : 'absent', fluted: g ? getComputedStyle(g).boxShadow : 'absent' };
    });
    expect(r.caustics).toBe('none');
    expect(r.blueprint).toBe('none');
    expect(r.fluted).toBe('none');
    await expect(page.getByTestId('home-search')).toBeVisible();
    await ctx.close();
  });

  test('effets décoratifs : ignorés par les technologies d\'assistance, aucun texte ne dépend d\'eux', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByTestId('home')).toBeVisible();
    const hidden = await page.evaluate(() => Array.from(document.querySelectorAll('[data-effect="caustics"]')).every((e) => e.getAttribute('aria-hidden') === 'true'));
    expect(hidden).toBe(true);
  });

  test('accueil connecté : le nombre de références par secteur vient du catalogue et le lien ouvre le catalogue filtré', async ({ page }) => {
    await login(page);
    await page.goto('/');                                                                                     // retour à l'accueil (session restaurée sans jeton stocké)
    const count = async (s: string) => {
      const el = page.getByTestId(`home-sector-count-${s}`);
      await expect(el).toContainText(/\d+ référence/, { timeout: 15_000 });
      return Number(/(\d+) référence/.exec(await el.innerText())![1]);
    };
    const aero = await count('AERONAUTICS');
    expect(aero).toBeGreaterThan(0);
    await page.getByTestId('home-sector-go-AERONAUTICS').click();
    await expect(page.getByTestId('catalog-count')).toContainText(new RegExp(`^${aero} référence`));     // même nombre que celui annoncé sur l'accueil
    await expect(page.getByTestId('sector-AERONAUTICS')).toHaveAttribute('aria-checked', 'true');
  });

  test('accueil : aucune violation axe (WCAG 2.0/2.1/2.2 A et AA automatisables), clair puis sombre', async ({ page }) => {
    const AXE = fs.readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8');
    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await page.goto('/');
      await expect(page.getByTestId('home')).toBeVisible();
      await page.waitForTimeout(1200);
      await page.addScriptTag({ content: AXE });
      const v = await page.evaluate(async () => {
        const res = await (window as unknown as { axe: { run: (d: Document, o: object) => Promise<{ violations: { id: string; nodes: unknown[] }[] }> } }).axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] } });
        return res.violations.map((x) => `${x.id}×${x.nodes.length}`);
      });
      expect(v, `violations axe (${scheme})`).toEqual([]);
    }
  });
});
