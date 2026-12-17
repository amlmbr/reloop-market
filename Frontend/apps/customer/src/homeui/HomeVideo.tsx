/**
 * Film de présentation de l'accueil — version NATIVE (iOS / Android) avec expo-video : affiche légère + bouton de lecture ; le lecteur n'est monté (donc le film
 * n'est chargé) qu'après l'appui, la lecture démarre à l'initiative de l'utilisateur, avec la voix. Commandes, plein écran et son sont ceux du système.
 * « Fermer » démonte le lecteur. Si le film ne charge pas, un message utile remplace le lecteur et la transcription reste lisible. Le fichier est celui de l'application
 * web, lu à l'adresse EXPO_PUBLIC_MEDIA_URL (voir src/api/config.ts). Même code sur iOS, Android et web (react-native-web) : la transcription complète est toujours affichée sous le film
 * (pas de sous-titres incrustés). Le film est une PRÉSENTATION : ni preuve technique ni certification sectorielle.
 */
import React, { useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, BackHandler, Image, Platform, Pressable, View, findNodeHandle } from 'react-native';
import { router } from 'expo-router';
import { VideoView, useVideoPlayer } from 'expo-video';
import { Button, Card, Text, t } from '@reloop/ui';
import { borders, colors, radii, spacing } from '@reloop/design-tokens';
import { config } from '../api/config';
import { activeCue, parseVtt, type Cue } from '../services/captions';

const BASE = `${config.mediaUrl}/media/reloop-market-accueil`;
export const VIDEO = { src: `${BASE}.mp4`, srcWebm: `${BASE}.webm`, poster: `${BASE}-poster.jpg`, captions: `${BASE}.fr.vtt`, durationLabel: '30 s' };

/** Sources du même film : MP4 (H.264/AAC) partout ; sur le web seulement, WebM (VP9/Opus) en secours pour les navigateurs sans H.264 (iOS ne lit pas le WebM). */
const SOURCES = Platform.OS === 'web' ? [VIDEO.src, VIDEO.srcWebm] : [VIDEO.src];
function firstSource(): number {
  if (Platform.OS !== 'web' || typeof document === 'undefined') return 0;
  return document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E, mp4a.40.2"') ? 0 : 1;
}

export const TRANSCRIPT = [
  'Une réparation en attente. Une pièce qui peut changer la suite.',
  'ReLoop Market rapproche les professionnels des pièces de réemploi adaptées à leurs équipements.',
  "Dans l'automobile, l'aéronautique civile et l'industrie, chaque besoin devient une recherche. Chaque pièce conserve son histoire.",
  'Consultez les caractéristiques, vérifiez la compatibilité et comparez les propositions pour préparer votre réparation.',
  'ReLoop Market. Découvrez les pièces disponibles.',
];

/** Lecteur monté seulement pendant la lecture : sa création lance le chargement et la lecture. Les sous-titres (français, WebVTT du film) sont superposés par l'application, synchronisés sur le temps de lecture. */
function Player({ src, cues, captionsOn, onError }: { src: string; cues: Cue[]; captionsOn: boolean; onError: () => void }) {
  const player = useVideoPlayer(src, (p) => { p.timeUpdateEventInterval = 0.2; p.play(); });
  const [now, setNow] = useState(0);
  useEffect(() => {
    // Le web ignore parfois le play() demandé avant la fin du chargement : on relance dès que le film est prêt (la lecture reste celle d'un clic, avec la voix).
    const status = player.addListener('statusChange', ({ status: s }) => { if (s === 'error') onError(); else if (s === 'readyToPlay' && !player.playing) player.play(); });
    const time = player.addListener('timeUpdate', ({ currentTime }) => setNow(currentTime));
    return () => { status.remove(); time.remove(); };
  }, [player, onError]);
  const cue = captionsOn ? activeCue(cues, now) : null;
  return (
    <View style={{ width: '100%', height: '100%' }}>
      <VideoView testID="video-player" player={player} nativeControls fullscreenOptions={{ enable: true }} contentFit="contain" style={{ width: '100%', height: '100%', backgroundColor: '#000' }} />
      {cue ? (
        <View pointerEvents="none" {...({ 'aria-hidden': true, accessibilityElementsHidden: true, importantForAccessibility: 'no-hide-descendants' } as object)} style={{ position: 'absolute', left: spacing.sm, right: spacing.sm, bottom: 52, alignItems: 'center' }}>
          <Text testID="video-caption" style={{ color: '#FFFFFF', backgroundColor: 'rgba(0,0,0,0.78)', paddingHorizontal: spacing.sm, paddingVertical: 4, borderRadius: radii.sm, textAlign: 'center', overflow: 'hidden' }}>{cue.text}</Text>
        </View>
      ) : null}
    </View>
  );
}

/** Rend le focus à un élément : clavier sur le web, curseur du lecteur d'écran sur mobile. */
function focusNode(ref: React.RefObject<unknown>) {
  const node = ref.current as { focus?: () => void } | null;
  if (!node) return;
  if (Platform.OS === 'web') { node.focus?.(); return; }
  const tag = findNodeHandle(node as never);
  if (tag) AccessibilityInfo.setAccessibilityFocus(tag);
}

type State = 'poster' | 'playing' | 'error';

export function HomeVideo() {
  const [state, setState] = useState<State>('poster');
  const [attempt, setAttempt] = useState(0);
  const [source, setSource] = useState(firstSource);
  const onPlayerError = () => { if (source + 1 < SOURCES.length) setSource(source + 1); else setState('error'); };
  const [cues, setCues] = useState<Cue[]>([]);
  const [captionsOn, setCaptionsOn] = useState(true);
  const playRef = useRef<unknown>(null);
  const wasPlaying = useRef(false);
  const close = () => setState('poster');
  // Sous-titres : le fichier n'est lu qu'au premier lancement ; s'il manque, le film se lit sans (la transcription reste affichée plus bas).
  useEffect(() => {
    if (state !== 'playing' || cues.length) return;
    let live = true;
    fetch(VIDEO.captions).then((r) => (r.ok ? r.text() : '')).then((x) => { if (live) setCues(parseVtt(x)); }).catch(() => undefined);
    return () => { live = false; };
  }, [state, cues.length]);
  // Fermeture au clavier (Échap sur le web) et par le bouton Retour d'Android ; le focus revient au bouton de lecture.
  useEffect(() => {
    if (state !== 'playing') return undefined;
    wasPlaying.current = true;
    if (Platform.OS === 'web') {
      const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
      document.addEventListener('keydown', onKey);
      return () => document.removeEventListener('keydown', onKey);
    }
    const sub = BackHandler.addEventListener('hardwareBackPress', () => { close(); return true; });
    return () => sub.remove();
  }, [state]);
  useEffect(() => {
    if (state === 'poster' && wasPlaying.current) { wasPlaying.current = false; setTimeout(() => focusNode(playRef), 50); }
  }, [state]);
  const frame = { width: '100%' as const, aspectRatio: 1260 / 720, borderRadius: radii.lg, overflow: 'hidden' as const, backgroundColor: '#0B3D2E' };
  return (
    <View testID="home-video" accessibilityLabel={t('Film de présentation de ReLoop Market')} style={{ gap: spacing.md }}>
      <View style={{ gap: spacing.xs }}>
        <Text variant="heading" accessibilityRole="header">ReLoop Market en {VIDEO.durationLabel}</Text>
        <Text variant="small" muted>Film de présentation avec voix française. Le son démarre quand vous lancez la lecture.</Text>
        <View style={{ flexDirection: 'row' }}>
          <Button testID="video-catalog" label="Découvrir le catalogue" variant="secondary" onPress={() => router.navigate('/catalog')} />
        </View>
      </View>
      <View testID="video-frame" style={frame}>
        {state === 'playing' ? (
          <Player key={`${attempt}-${source}`} src={SOURCES[source]} cues={cues} captionsOn={captionsOn} onError={onPlayerError} />
        ) : (
          <>
            <Image testID="video-poster" source={{ uri: VIDEO.poster }} accessibilityLabel={t('Une pièce mécanique de réemploi, gros plan en atelier')} resizeMode="cover" style={{ width: '100%', height: '100%' }} />
            <View style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, alignItems: 'center', justifyContent: 'center', backgroundColor: 'rgba(11,61,46,0.35)', padding: spacing.md }}>
              {state === 'error' ? (
                <View accessibilityRole="alert" testID="video-error" style={{ backgroundColor: colors.surface, borderRadius: radii.lg, padding: spacing.lg, gap: spacing.sm, borderWidth: borders.strong, borderColor: colors.borderStrong }}>
                  <Text style={{ fontWeight: '700' }}>La vidéo n'a pas pu être chargée.</Text>
                  <Text variant="small">Le catalogue et la transcription restent disponibles. Vous pouvez réessayer.</Text>
                  <Button testID="video-retry" label="Réessayer" onPress={() => { setAttempt((a) => a + 1); setSource(firstSource()); setState('playing'); }} />
                </View>
              ) : (
                <Pressable ref={playRef as never} testID="video-play" accessibilityRole="button" accessibilityLabel={t('Lire le film de présentation, avec le son')} onPress={() => setState('playing')}
                  style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, backgroundColor: colors.highlight, borderRadius: radii.pill, paddingHorizontal: 22, paddingVertical: 12, borderWidth: borders.strong, borderColor: colors.borderStrong }}>
                  <Text style={{ fontWeight: '700' }}>▶  Lire le film ({VIDEO.durationLabel})</Text>
                </Pressable>
              )}
            </View>
          </>
        )}
      </View>
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
        {state === 'playing' ? <Button testID="video-close" label="Fermer la vidéo" variant="secondary" accessibilityLabel="Fermer la vidéo et revenir à l'affiche (touche Échap)" onPress={close} /> : null}
        {state === 'playing' ? <Button testID="video-captions-toggle" label={captionsOn ? 'Sous-titres : activés' : 'Sous-titres : désactivés'} variant="ghost" accessibilityLabel={captionsOn ? 'Désactiver les sous-titres' : 'Activer les sous-titres'} {...({ role: 'switch', 'aria-checked': captionsOn } as object)} onPress={() => setCaptionsOn((v) => !v)} /> : null}
        <Text variant="caption" muted style={{ flexShrink: 1 }}>Présentation de la plateforme : ce film ne constitue ni une preuve technique ni une certification sectorielle. Visuels illustratifs.</Text>
      </View>
      <Card testID="video-transcript" style={{ gap: spacing.xs }}>
        <Text style={{ fontWeight: '700' }}>Transcription du film</Text>
        {TRANSCRIPT.map((l) => <Text key={l} variant="small">{l}</Text>)}
      </Card>
    </View>
  );
}
