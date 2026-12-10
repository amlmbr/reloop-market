/**
 * Film de présentation de l'accueil — version NATIVE (iOS / Android) avec expo-video : affiche légère + bouton de lecture ; le lecteur n'est monté (donc le film
 * n'est chargé) qu'après l'appui, la lecture démarre à l'initiative de l'utilisateur, avec la voix. Commandes, plein écran et son sont ceux du système.
 * « Fermer » démonte le lecteur. Si le film ne charge pas, un message utile remplace le lecteur et la transcription reste lisible. Le fichier est celui de l'application
 * web, lu à l'adresse EXPO_PUBLIC_MEDIA_URL (voir src/api/config.ts). Même code sur iOS, Android et web (react-native-web) : la transcription complète est toujours affichée sous le film
 * (pas de sous-titres incrustés). Le film est une PRÉSENTATION : ni preuve technique ni certification sectorielle.
 */
import React, { useEffect, useState } from 'react';
import { Image, Platform, Pressable, View } from 'react-native';
import { router } from 'expo-router';
import { VideoView, useVideoPlayer } from 'expo-video';
import { Button, Card, Text } from '@reloop/ui';
import { borders, colors, radii, spacing } from '@reloop/design-tokens';
import { config } from '../api/config';

const BASE = `${config.mediaUrl}/media/reloop-market-accueil`;
export const VIDEO = { src: `${BASE}.mp4`, srcWebm: `${BASE}.webm`, poster: `${BASE}-poster.jpg`, durationLabel: '30 s' };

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

/** Lecteur monté seulement pendant la lecture : sa création lance le chargement et la lecture. */
function Player({ src, onError }: { src: string; onError: () => void }) {
  const player = useVideoPlayer(src, (p) => { p.play(); });
  useEffect(() => {
    // Le web ignore parfois le play() demandé avant la fin du chargement : on relance dès que le film est prêt (la lecture reste celle d'un clic, avec la voix).
    const sub = player.addListener('statusChange', ({ status }) => { if (status === 'error') onError(); else if (status === 'readyToPlay' && !player.playing) player.play(); });
    return () => sub.remove();
  }, [player, onError]);
  return <VideoView testID="video-player" player={player} nativeControls fullscreenOptions={{ enable: true }} contentFit="contain" style={{ width: '100%', height: '100%', backgroundColor: '#000' }} />;
}

type State = 'poster' | 'playing' | 'error';

export function HomeVideo() {
  const [state, setState] = useState<State>('poster');
  const [attempt, setAttempt] = useState(0);
  const [source, setSource] = useState(firstSource);
  const onPlayerError = () => { if (source + 1 < SOURCES.length) setSource(source + 1); else setState('error'); };
  const frame = { width: '100%' as const, aspectRatio: 1260 / 720, borderRadius: radii.lg, overflow: 'hidden' as const, backgroundColor: '#0B3D2E' };
  return (
    <View testID="home-video" accessibilityLabel="Film de présentation de ReLoop Market" style={{ gap: spacing.md }}>
      <View style={{ gap: spacing.xs }}>
        <Text variant="heading" accessibilityRole="header">ReLoop Market en {VIDEO.durationLabel}</Text>
        <Text variant="small" muted>Film de présentation avec voix française. Le son démarre quand vous lancez la lecture.</Text>
        <View style={{ flexDirection: 'row' }}>
          <Button testID="video-catalog" label="Découvrir le catalogue" variant="secondary" onPress={() => router.navigate('/catalog')} />
        </View>
      </View>
      <View testID="video-frame" style={frame}>
        {state === 'playing' ? (
          <Player key={`${attempt}-${source}`} src={SOURCES[source]} onError={onPlayerError} />
        ) : (
          <>
            <Image testID="video-poster" source={{ uri: VIDEO.poster }} accessibilityLabel="Une pièce mécanique de réemploi, gros plan en atelier" resizeMode="cover" style={{ width: '100%', height: '100%' }} />
            <View style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, alignItems: 'center', justifyContent: 'center', backgroundColor: 'rgba(11,61,46,0.35)', padding: spacing.md }}>
              {state === 'error' ? (
                <View accessibilityRole="alert" testID="video-error" style={{ backgroundColor: colors.surface, borderRadius: radii.lg, padding: spacing.lg, gap: spacing.sm, borderWidth: borders.strong, borderColor: colors.borderStrong }}>
                  <Text style={{ fontWeight: '700' }}>La vidéo n'a pas pu être chargée.</Text>
                  <Text variant="small">Le catalogue et la transcription restent disponibles. Vous pouvez réessayer.</Text>
                  <Button testID="video-retry" label="Réessayer" onPress={() => { setAttempt((a) => a + 1); setSource(firstSource()); setState('playing'); }} />
                </View>
              ) : (
                <Pressable testID="video-play" accessibilityRole="button" accessibilityLabel="Lire le film de présentation, avec le son" onPress={() => setState('playing')}
                  style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, backgroundColor: colors.highlight, borderRadius: radii.pill, paddingHorizontal: 22, paddingVertical: 12, borderWidth: borders.strong, borderColor: colors.borderStrong }}>
                  <Text style={{ fontWeight: '700' }}>▶  Lire le film ({VIDEO.durationLabel})</Text>
                </Pressable>
              )}
            </View>
          </>
        )}
      </View>
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
        {state === 'playing' ? <Button testID="video-close" label="Fermer la vidéo" variant="secondary" accessibilityLabel="Fermer la vidéo et revenir à l'affiche" onPress={() => setState('poster')} /> : null}
        <Text variant="caption" muted style={{ flexShrink: 1 }}>Présentation de la plateforme : ce film ne constitue ni une preuve technique ni une certification sectorielle. Visuels illustratifs.</Text>
      </View>
      <Card testID="video-transcript" style={{ gap: spacing.xs }}>
        <Text style={{ fontWeight: '700' }}>Transcription du film</Text>
        {TRANSCRIPT.map((l) => <Text key={l} variant="small">{l}</Text>)}
      </Card>
    </View>
  );
}
