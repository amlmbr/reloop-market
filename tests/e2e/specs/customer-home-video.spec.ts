/**
 * Film de présentation de l'accueil (même code React Native que sur Android/iOS, exécuté ici via react-native-web et expo-video) : affiche légère sans chargement du média,
 * lecture avec voix déclenchée par l'utilisateur, bouton « Fermer », accès au catalogue pendant le chargement, message utile si le média est absent, transcription toujours visible, bureau et téléphone.
 * Le film est servi en MP4 (H.264/AAC) puis, sur le web seulement, WebM (VP9/Opus) : le Chromium de Playwright n'a pas H.264, il lit donc la source WebM du MÊME film.
 * Pas de sous-titres incrustés (le composant natif n'en a pas) : la transcription complète est affichée sous le film.
 */
import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { clippedElements } from '../support.ts';

const here = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(here, '..', '..', '..', 'docs', 'evidence', 'cloture-20261120', 'captures');
fs.mkdirSync(SHOTS, { recursive: true });

const mediaRequests = (page: Page) => { const urls: string[] = []; page.on('request', (r) => { if (/\/media\/reloop-market-accueil\.(mp4|webm|fr\.vtt)/.test(r.url())) urls.push(r.url().split('/').pop()!); }); return urls; };

test.describe('Accueil : film de présentation', () => {
  test('affiche légère, aucun média chargé avant le clic ; lecture avec la voix, durée, pause, fermeture et relecture', async ({ page }) => {
    const media = mediaRequests(page);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await expect(page.getByTestId('home-video')).toBeVisible();
    await expect(page.getByTestId('video-poster')).toBeVisible();
    await expect(page.getByTestId('video-play')).toBeVisible();
    await expect(page.locator('video')).toHaveCount(0);
    await page.waitForTimeout(800);
    expect(media.filter((m) => m.endsWith('.mp4') || m.endsWith('.webm') || m.endsWith('.vtt')), 'chargement différé : aucun média avant le clic').toEqual([]);
    const posterImg = page.getByTestId('video-poster').locator('img');
    await posterImg.evaluate((img: HTMLImageElement) => img.decode());
    expect(await posterImg.evaluate((i: HTMLImageElement) => i.naturalWidth), 'affiche réellement décodée').toBeGreaterThan(500);
    await page.screenshot({ path: path.join(SHOTS, 'accueil-video-bureau-affiche.png') });

    await page.getByTestId('video-play').click();
    const video = page.locator('video');
    await expect(video).toBeVisible();
    await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.readyState), { timeout: 20_000 }).toBeGreaterThanOrEqual(2);
    await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime), { timeout: 15_000, message: 'la lecture avance' }).toBeGreaterThan(1);
    const info = await video.evaluate((v: HTMLVideoElement) => ({ duration: v.duration, muted: v.muted, volume: v.volume, w: v.videoWidth, h: v.videoHeight, paused: v.paused, src: v.currentSrc.split('/').pop(),
      audioBytes: (v as unknown as { webkitAudioDecodedByteCount?: number }).webkitAudioDecodedByteCount ?? -1 }));
    expect(info.duration).toBeGreaterThan(30); expect(info.duration).toBeLessThan(31.5);
    expect(info.muted, 'lecture avec la voix : non muette').toBe(false); expect(info.volume).toBeGreaterThan(0); expect(info.paused).toBe(false);
    expect(info.w).toBeGreaterThanOrEqual(1200);
    if (info.audioBytes >= 0) expect(info.audioBytes, 'des octets audio ont été décodés (piste sonore lue)').toBeGreaterThan(0);
    console.log(`VIDEO source=${info.src} durée=${info.duration.toFixed(2)} s ${info.w}x${info.h} audio=${info.audioBytes}`);
    await page.screenshot({ path: path.join(SHOTS, 'accueil-video-bureau-lecture.png') });
    // pause (lecteur), puis « Fermer la vidéo » : le lecteur est démonté et l'affiche avec le bouton de lecture revient
    await video.evaluate((v: HTMLVideoElement) => v.pause());
    expect(await video.evaluate((v: HTMLVideoElement) => v.paused)).toBe(true);
    await page.getByTestId('video-close').click();
    await expect(page.locator('video')).toHaveCount(0);
    await expect(page.getByTestId('video-play')).toBeVisible();
    // relecture : le bouton de lecture relance le film
    await page.getByTestId('video-play').click();
    await expect(page.locator('video')).toBeVisible();
  });

  test('sous-titres français synchronisés sur le film et désactivables ; Échap ferme le film et rend le focus au bouton de lecture', async ({ page }) => {
    const vtt = fs.readFileSync(path.join(here, '..', '..', '..', 'Frontend', 'apps', 'customer', 'public', 'media', 'reloop-market-accueil.fr.vtt'), 'utf8');
    const blocks = vtt.split(/\r?\n\r?\n/).filter((b) => b.includes('-->'));
    const sec = (s: string) => { const [h, m, r] = s.trim().split(':'); return Number(h) * 3600 + Number(m) * 60 + Number(r); };
    const cue = (i: number) => { const lines = blocks[i].split(/\r?\n/); const k = lines.findIndex((l) => l.includes('-->')); return { start: sec(lines[k].split('-->')[0]), text: lines.slice(k + 1).join(' ').trim() }; };
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await page.getByTestId('video-play').click();
    const video = page.locator('video');
    await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime), { timeout: 20_000 }).toBeGreaterThan(0.3);
    await expect(page.getByTestId('video-caption')).toContainText('Une réparation en attente');            // la première ligne s'affiche dès le début
    // la ligne suit le temps : on se place au milieu d'une autre ligne du fichier réel
    const later = cue(3);
    await video.evaluate((v: HTMLVideoElement, t: number) => { v.currentTime = t; }, later.start + 0.4);
    await expect(page.getByTestId('video-caption')).toContainText(later.text.slice(0, 20), { timeout: 10_000 });
    await expect(page.getByTestId('video-caption')).toHaveAttribute('data-testid', 'video-caption');
    // désactivables
    await page.getByTestId('video-captions-toggle').click();
    await expect(page.getByTestId('video-captions-toggle')).toContainText('désactivés');
    await expect(page.getByTestId('video-caption')).toHaveCount(0);
    await page.getByTestId('video-captions-toggle').click();
    await expect(page.getByTestId('video-captions-toggle')).toContainText('activés');
    // Échap ferme le lecteur ; le focus revient au bouton de lecture
    await page.keyboard.press('Escape');
    await expect(page.locator('video')).toHaveCount(0);
    await expect(page.getByTestId('video-play')).toBeFocused();
  });

  test('source de secours : MP4 indisponible, le même film est lu en WebM (VP9/Opus) avec la voix', async ({ page }) => {
    await page.route(/reloop-market-accueil\.mp4/, (route) => route.abort());
    await page.goto('/');
    await page.getByTestId('video-play').click();
    const video = page.locator('video');
    await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentSrc.split('/').pop()), { timeout: 20_000 }).toBe('reloop-market-accueil.webm');
    await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime), { timeout: 20_000 }).toBeGreaterThan(1);
    expect(await video.evaluate((v: HTMLVideoElement) => ({ d: v.duration, muted: v.muted, w: v.videoWidth }))).toMatchObject({ muted: false, w: 1260 });
  });

  test('le catalogue reste accessible pendant le chargement du média (média volontairement retardé)', async ({ page }) => {
    await page.route(/reloop-market-accueil\.(mp4|webm)/, async (route) => { await new Promise((r) => setTimeout(r, 6000)); await route.continue(); });
    await page.goto('/');
    await page.getByTestId('video-play').click();
    await expect(page.locator('video')).toBeVisible();
    await page.getByTestId('video-catalog').click();                     // action vers le catalogue directement sur l'accueil, pendant le chargement
    await expect(page).toHaveURL(/\/catalog/);
  });

  test('média indisponible : message utile, catalogue et transcription disponibles, nouvelle tentative possible', async ({ page }) => {
    let broken = true;
    await page.route(/reloop-market-accueil\.(mp4|webm)/, (route) => (broken ? route.abort() : route.continue()));
    await page.goto('/');
    await page.getByTestId('video-play').click();
    await expect(page.getByTestId('video-error')).toContainText("n'a pas pu être chargée");
    await expect(page.getByTestId('video-catalog')).toBeVisible();
    await expect(page.getByTestId('video-transcript')).toContainText('Une pièce qui peut changer la suite');
    broken = false;
    await page.getByTestId('video-retry').click();
    await expect(page.locator('video')).toBeVisible();
    await expect.poll(() => page.locator('video').evaluate((v: HTMLVideoElement) => v.readyState), { timeout: 20_000 }).toBeGreaterThanOrEqual(2);
  });

  test('réduction des mouvements : aucune lecture automatique ni animation, le film ne démarre qu\'au clic ; transcription complète', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto('/');
    await page.waitForTimeout(1500);
    await expect(page.locator('video')).toHaveCount(0);
    const transcript = page.getByTestId('video-transcript');
    for (const phrase of ['Une réparation en attente', 'adaptées à leurs équipements', "l'aéronautique civile et l'industrie", 'vérifiez la compatibilité', 'Découvrez les pièces disponibles']) await expect(transcript).toContainText(phrase);
  });

  test('téléphone (390 px) : ratio conservé, aucun débordement, bouton de lecture et accès au catalogue utilisables ; capture', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/');
    const frame = page.getByTestId('video-frame');
    await frame.scrollIntoViewIfNeeded();
    const box = (await frame.boundingBox())!;
    expect(box.width).toBeLessThanOrEqual(390);
    expect(Math.abs(box.width / box.height - 1260 / 720), 'ratio du film conservé').toBeLessThan(0.03);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await clippedElements(page)).toEqual([]);
    expect((await page.getByTestId('video-play').boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await page.screenshot({ path: path.join(SHOTS, 'accueil-video-mobile-affiche.png') });
    await page.getByTestId('video-play').click();
    await expect.poll(() => page.locator('video').evaluate((v: HTMLVideoElement) => v.currentTime), { timeout: 20_000 }).toBeGreaterThan(0.5);
    await page.screenshot({ path: path.join(SHOTS, 'accueil-video-mobile-lecture.png') });
  });
});
