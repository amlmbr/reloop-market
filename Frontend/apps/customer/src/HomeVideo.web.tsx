/**
 * Film de présentation de l'accueil (web) : affiche légère + bouton de lecture ; le média n'est PAS chargé avant le clic (preload="none" puis montage tardif),
 * la lecture démarre à l'initiative de l'utilisateur, donc avec la voix. Pause, volume, plein écran et sous-titres sont ceux du lecteur du navigateur (clavier compris) ;
 * « Fermer » démonte le lecteur. Le catalogue reste accessible pendant le chargement. Si le média ne charge pas, un message utile remplace le lecteur.
 * Réduction des mouvements : aucune lecture automatique, aucune animation d'entrée ; le survol n'anime rien.
 * Transcription complète toujours disponible sous le film. Le film est une PRÉSENTATION : ni preuve technique ni certification sectorielle.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { View } from 'react-native';
import { router } from 'expo-router';
import { Button, Text } from '@reloop/ui';
import { borders, colors, lightColors, radii, spacing } from '@reloop/design-tokens';

const BASE = '/media/reloop-market-accueil';
export const VIDEO = { src: `${BASE}.mp4`, srcWebm: `${BASE}.webm`, poster: `${BASE}-poster.jpg`, captions: `${BASE}.fr.vtt`, durationLabel: '30 s' };

/** Transcription : identique à la narration du média final (voir public/media/README.md). */
export const TRANSCRIPT = [
  'Une réparation en attente. Une pièce qui peut changer la suite.',
  'ReLoop Market rapproche les professionnels des pièces de réemploi adaptées à leurs équipements.',
  "Dans l'automobile, l'aéronautique civile et l'industrie, chaque besoin devient une recherche. Chaque pièce conserve son histoire.",
  'Consultez les caractéristiques, vérifiez la compatibilité et comparez les propositions pour préparer votre réparation.',
  'ReLoop Market. Découvrez les pièces disponibles.',
];

type State = 'poster' | 'playing' | 'error';

function btn(bg: string, fg: string): React.CSSProperties {
  return { background: bg, color: fg, border: `${borders.strong}px solid ${colors.borderStrong}`, borderRadius: radii.pill, padding: '10px 22px', fontWeight: 700, cursor: 'pointer', minHeight: 44, fontSize: 16 };
}

export function HomeVideo() {
  const [state, setState] = useState<State>('poster');
  const [attempt, setAttempt] = useState(0);
  const playRef = useRef<HTMLButtonElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const wasOpen = useRef(false);

  const close = useCallback(() => setState('poster'), []);
  useEffect(() => {
    if (state === 'playing') { wasOpen.current = true; videoRef.current?.focus(); }
    else if (wasOpen.current) { wasOpen.current = false; playRef.current?.focus(); }   // le focus revient au bouton de lecture après « Fermer »
  }, [state]);
  useEffect(() => {
    if (state !== 'playing') return undefined;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [state, close]);

  const frame: React.CSSProperties = { position: 'relative', width: '100%', aspectRatio: '1260 / 720', borderRadius: radii.lg, overflow: 'hidden', background: '#0B3D2E', border: `${borders.strong}px solid ${colors.borderStrong}` };
  return (
    <View testID="home-video" accessibilityLabel="Film de présentation de ReLoop Market" style={{ gap: spacing.md }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: spacing.sm }}>
        <View style={{ flexShrink: 1 }}>
          <Text variant="heading" accessibilityRole="header">ReLoop Market en {VIDEO.durationLabel}</Text>
          <Text variant="small" muted>Film de présentation avec voix française. Le son démarre quand vous lancez la lecture.</Text>
        </View>
        <Button testID="video-catalog" label="Découvrir le catalogue" variant="secondary" onPress={() => router.navigate('/catalog')} />
      </View>

      <div style={frame} data-testid="video-frame">
        {state === 'playing' ? (
          <video key={attempt} ref={videoRef} data-testid="video-player" poster={VIDEO.poster} controls autoPlay playsInline preload="auto" tabIndex={0}
            aria-label="Film de présentation de ReLoop Market, avec sous-titres en français"
            style={{ width: '100%', height: '100%', display: 'block', background: '#000' }}>
            {/* MP4 (H.264/AAC) d'abord ; WebM (VP9/Opus) pour les navigateurs sans H.264. Une erreur de chargement survient sur la DERNIÈRE source, pas sur <video>. */}
            <source src={VIDEO.src} type="video/mp4" />
            <source src={VIDEO.srcWebm} type="video/webm" onError={() => setState('error')} />
            <track kind="captions" srcLang="fr" label="Français" src={VIDEO.captions} default />
            Votre navigateur ne lit pas la vidéo : consultez la transcription ci-dessous.
          </video>
        ) : (
          <>
            <img src={VIDEO.poster} alt="Une pièce mécanique de réemploi, gros plan en atelier" loading="lazy" decoding="async" data-testid="video-poster" style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
            <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'linear-gradient(0deg, rgba(11,61,46,0.55), rgba(11,61,46,0.10))', padding: spacing.md, textAlign: 'center' }}>
              {state === 'error' ? (
                <div role="alert" data-testid="video-error" style={{ background: colors.surface, color: colors.ink, borderRadius: radii.lg, padding: spacing.lg, maxWidth: 420, border: `${borders.strong}px solid ${colors.borderStrong}` }}>
                  <p style={{ margin: 0, fontWeight: 700 }}>La vidéo n'a pas pu être chargée.</p>
                  <p style={{ margin: `${spacing.xs}px 0 ${spacing.md}px` }}>Le catalogue et la transcription restent disponibles. Vous pouvez réessayer.</p>
                  <button type="button" data-testid="video-retry" onClick={() => { setAttempt((a) => a + 1); setState('playing'); }} style={btn(colors.accent, '#FFFFFF')}>Réessayer</button>
                </div>
              ) : (
                <button ref={playRef} type="button" data-testid="video-play" aria-label="Lire le film de présentation, avec le son" onClick={() => setState('playing')} style={{ ...btn(colors.highlight, lightColors.ink), minHeight: 56, fontSize: 18, display: 'inline-flex', alignItems: 'center', gap: 10 }}>
                  <span aria-hidden="true" style={{ fontSize: 22 }}>▶</span> Lire le film ({VIDEO.durationLabel})
                </button>
              )}
            </div>
          </>
        )}
      </div>

      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
        {state === 'playing' ? <Button testID="video-close" label="Fermer la vidéo" variant="secondary" accessibilityLabel="Fermer la vidéo et revenir à l'affiche" onPress={close} /> : null}
        <Text variant="caption" muted style={{ flexShrink: 1 }}>Présentation de la plateforme : ce film ne constitue ni une preuve technique ni une certification sectorielle. Visuels illustratifs.</Text>
      </View>
      <details data-testid="video-transcript" style={{ fontFamily: 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif', background: colors.surface, border: `${borders.thin}px solid ${colors.border}`, borderRadius: radii.md, padding: spacing.md }}>
        <summary style={{ cursor: 'pointer', fontWeight: 700, color: colors.ink, minHeight: 32 }}>Transcription du film</summary>
        <div style={{ color: colors.ink, marginTop: spacing.sm }}>{TRANSCRIPT.map((l) => <p key={l} style={{ margin: `0 0 ${spacing.xs}px` }}>{l}</p>)}</div>
      </details>
    </View>
  );
}
