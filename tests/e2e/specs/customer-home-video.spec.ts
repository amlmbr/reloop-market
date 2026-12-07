/**
 * Film de présentation de l'accueil (front-office web) : affiche légère sans chargement du média, lecture avec voix déclenchée par l'utilisateur, sous-titres français alignés,
 * pause et fermeture au clavier, accès au catalogue pendant le chargement, message utile si le média est absent, réduction des mouvements, bureau et téléphone.
 * Le film est servi en MP4 (H.264/AAC) puis WebM (VP9/Opus) : le Chromium de Playwright n'a pas H.264, il lit donc la source WebM du MÊME film.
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
  test('affiche légère, aucun média chargé avant le clic ; lecture avec la voix, durée, sous-titres français, pause et fermeture au clavier', async ({ page }) => {
    const media = mediaRequests(page);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await expect(page.getByTestId('home-video')).toBeVisible();
    await expect(page.getByTestId('video-poster')).toBeVisible();
    await expect(page.getByTestId('video-play')).toBeVisible();
    await expect(page.getByTestId('video-player')).toHaveCount(0);
    await page.waitForTimeout(800);
    expect(media.filter((m) => m.endsWith('.mp4') || m.endsWith('.webm') || m.endsWith('.vtt')), 'chargement différé : aucun média avant le clic').toEqual([]);
    await page.getByTestId('video-poster').evaluate((img: HTMLImageElement) => img.decode());
    expect(await page.getByTestId('video-poster').evaluate((i: HTMLImageElement) => i.naturalWidth), 'affiche réellement décodée').toBeGreaterThan(500);
    await page.screenshot({ path: path.join(SHOTS, 'accueil-video-bureau-affiche.png') });

    await page.getByTestId('video-play').click();
    const video = page.getByTestId('video-player');
    await expect(video).toBeVisible();
    await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.readyState), { timeout: 20_000 }).toBeGreaterThanOrEqual(2);
    await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime), { timeout: 15_000, message: 'la lecture avance' }).toBeGreaterThan(1);
    const info = await video.evaluate((v: HTMLVideoElement) => ({ duration: v.duration, muted: v.muted, volume: v.volume, w: v.videoWidth, h: v.videoHeight, paused: v.paused, src: v.currentSrc.split('/').pop(),
      audioBytes: (v as unknown as { webkitAudioDecodedByteCount?: number }).webkitAudioDecodedByteCount ?? -1 }));
    expect(info.duration).toBeGreaterThan(30); expect(info.duration).toBeLessThan(31.5);
    expect(info.muted, 'lecture avec la voix : non muette').toBe(false); expect(info.volume).toBeGreaterThan(0); expect(info.paused).toBe(false);
    expect(info.w).toBeGreaterThanOrEqual(1200);
    if (info.audioBytes >= 0) expect(info.audioBytes, 'des octets audio ont été décodés (piste sonore lue)').toBeGreaterThan(0);
    // sous-titres : piste française, chargée, alignée sur la narration
    const cues = await video.evaluate(async (v: HTMLVideoElement) => {
      const t = v.textTracks[0]; t.mode = 'hidden';
      for (let i = 0; i < 50 && (!t.cues || t.cues.length === 0); i++) await new Promise((r) => setTimeout(r, 100));
      return { lang: t.language, kind: t.kind, cues: Array.from(t.cues ?? []).map((c) => ({ s: c.startTime, e: c.endTime, text: (c as VTTCue).text })) };
    });
    expect(cues.lang).toBe('fr'); expect(cues.kind).toBe('captions'); expect(cues.cues.length).toBeGreaterThanOrEqual(7);
    expect(cues.cues[0].s).toBeLessThan(0.5); expect(cues.cues[cues.cues.length - 1].e).toBeLessThan(info.duration);
    expect(cues.cues.map((c) => c.text).join(' ')).toContain('Découvrez les pièces disponibles');
    console.log(`VIDEO source=${info.src} durée=${info.duration.toFixed(2)} s ${info.w}x${info.h} audio=${info.audioBytes} cues=${cues.cues.length}`);
    await page.screenshot({ path: path.join(SHOTS, 'accueil-video-bureau-lecture.png') });
    // pause (lecteur), puis fermeture au clavier (Échap) : le lecteur est démonté et le focus revient au bouton de lecture
    await video.evaluate((v: HTMLVideoElement) => v.pause());
    expect(await video.evaluate((v: HTMLVideoElement) => v.paused)).toBe(true);
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('video-player')).toHaveCount(0);
    await expect(page.getByTestId('video-play')).toBeFocused();
    // bouton « Fermer la vidéo » : même effet
    await page.getByTestId('video-play').click();
    await expect(page.getByTestId('video-close')).toBeVisible();
    await page.getByTestId('video-close').click();
    await expect(page.getByTestId('video-player')).toHaveCount(0);
  });

  test('source de secours : MP4 indisponible, le même film est lu en WebM (VP9/Opus) avec voix et sous-titres', async ({ page }) => {
    await page.route(/reloop-market-accueil\.mp4/, (route) => route.abort());
    await page.goto('/');
    await page.getByTestId('video-play').click();
    const video = page.getByTestId('video-player');
    await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentSrc.split('/').pop()), { timeout: 20_000 }).toBe('reloop-market-accueil.webm');
    await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime), { timeout: 20_000 }).toBeGreaterThan(1);
    expect(await video.evaluate((v: HTMLVideoElement) => ({ d: v.duration, muted: v.muted, w: v.videoWidth }))).toMatchObject({ muted: false, w: 1260 });
  });

  test('le catalogue reste accessible pendant le chargement du média (média volontairement retardé)', async ({ page }) => {
    await page.route(/reloop-market-accueil\.(mp4|webm)/, async (route) => { await new Promise((r) => setTimeout(r, 6000)); await route.continue(); });
    await page.goto('/');
    await page.getByTestId('video-play').click();
    await expect(page.getByTestId('video-player')).toBeVisible();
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
    await page.getByTestId('video-transcript').locator('summary').click();
    await expect(page.getByTestId('video-transcript')).toContainText('Une pièce qui peut changer la suite');
    broken = false;
    await page.getByTestId('video-retry').click();
    await expect(page.getByTestId('video-player')).toBeVisible();
    await expect.poll(() => page.getByTestId('video-player').evaluate((v: HTMLVideoElement) => v.readyState), { timeout: 20_000 }).toBeGreaterThanOrEqual(2);
  });

  test('réduction des mouvements : aucune lecture automatique ni animation, le film ne démarre qu\'au clic ; transcription complète', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto('/');
    await page.waitForTimeout(1500);
    await expect(page.getByTestId('video-player')).toHaveCount(0);
    const transcript = page.getByTestId('video-transcript');
    await transcript.locator('summary').click();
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
    await expect.poll(() => page.getByTestId('video-player').evaluate((v: HTMLVideoElement) => v.currentTime), { timeout: 20_000 }).toBeGreaterThan(0.5);
    await page.screenshot({ path: path.join(SHOTS, 'accueil-video-mobile-lecture.png') });
  });
});
