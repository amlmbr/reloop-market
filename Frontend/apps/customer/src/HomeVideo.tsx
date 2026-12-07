/**
 * Film de présentation de l'accueil — version NATIVE (iOS / Android) : la lecture intégrée n'est PAS implémentée (aucun module vidéo n'est installé avec Expo SDK 58 dans ce projet).
 * L'écran affiche la transcription et ouvre le fichier dans le lecteur du système. Statut : non testé sur appareil. La version web (HomeVideo.web.tsx) est la version vérifiée.
 */
import React from 'react';
import { Linking, View } from 'react-native';
import { router } from 'expo-router';
import { Button, Card, Text } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';

export const TRANSCRIPT = [
  'Une réparation en attente. Une pièce qui peut changer la suite.',
  'ReLoop Market rapproche les professionnels des pièces de réemploi adaptées à leurs équipements.',
  "Dans l'automobile, l'aéronautique civile et l'industrie, chaque besoin devient une recherche. Chaque pièce conserve son histoire.",
  'Consultez les caractéristiques, vérifiez la compatibilité et comparez les propositions pour préparer votre réparation.',
  'ReLoop Market. Découvrez les pièces disponibles.',
];

export function HomeVideo() {
  return (
    <Card testID="home-video" style={{ gap: spacing.sm }}>
      <Text variant="heading" accessibilityRole="header">ReLoop Market en 30 s</Text>
      <Text muted>Film de présentation. La lecture intégrée n'est disponible que dans la version web ; voici la transcription.</Text>
      {TRANSCRIPT.map((l) => <Text key={l} variant="small">{l}</Text>)}
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        <Button testID="video-catalog" label="Découvrir le catalogue" onPress={() => router.navigate('/catalog')} />
        <Button label="Ouvrir le film" variant="secondary" onPress={() => void Linking.openURL('/media/reloop-market-accueil.mp4')} />
      </View>
    </Card>
  );
}
