/**
 * Carte de suivi d'une livraison : tuiles OpenStreetMap affichées comme des images (aucune bibliothèque ajoutée, fonctionne sur le web et en natif), repères « destination » et « livreur ».
 * Le navigateur demande les tuiles à tile.openstreetmap.org : la zone affichée est donc connue de ce service. Attribution obligatoire affichée. Usage de démonstration (volume faible).
 */
import React, { useState } from 'react';
import { Image, Linking, Platform, Pressable, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { borders, colors, decimal, radii, spacing } from '@reloop/design-tokens';
import { t } from './i18n';
import { ETA_SPEED_KMH, TILE, deliveryPhase, distanceKm, etaClock, etaMinutes, fitZoom, project, type GeoPoint } from './map-math';
import { Text } from './index';

export { demoRoute, distanceKm, etaClock, etaMinutes, deliveryPhase, ETA_SPEED_KMH } from './map-math';

/** Une tuile : balise `img` sur le web (l'origine est transmise, comme le demande OpenStreetMap), `Image` en natif. */
function Tile({ uri, x, y }: { uri: string; x: number; y: number }) {
  const place = { position: 'absolute' as const, left: x, top: y, width: TILE, height: TILE };
  if (Platform.OS !== 'web') return <Image source={{ uri }} style={place} />;
  return React.createElement('img', { src: uri, alt: '', 'data-tile': true, referrerPolicy: 'strict-origin-when-cross-origin', draggable: false, style: { ...place, maxWidth: 'none' } });
}

function Marker({ x, y, icon, color, label, testID, tag, tagSide = 'right' }: { x: number; y: number; icon: keyof typeof Ionicons.glyphMap; color: string; label: string; testID: string; tag?: string; tagSide?: 'left' | 'right' }) {
  return (
    <>
      {tag ? <View pointerEvents="none" style={{ position: 'absolute', top: y - 12, ...(tagSide === 'right' ? { left: x + 22 } : { right: undefined, left: x - 22 - 70 }), width: 70, alignItems: tagSide === 'right' ? 'flex-start' : 'flex-end' }}>
        <View style={{ backgroundColor: color, borderRadius: 10, paddingHorizontal: 8, paddingVertical: 2 }}><Text variant="caption" style={{ color: '#FFFFFF', fontWeight: '700' }}>{t(tag)}</Text></View>
      </View> : null}
    <View testID={testID} accessible accessibilityLabel={t(label)} style={{ position: 'absolute', left: x - 18, top: y - 18, width: 36, height: 36, borderRadius: 18, backgroundColor: color, borderWidth: 3, borderColor: '#FFFFFF', alignItems: 'center', justifyContent: 'center' }}>
      <Ionicons name={icon} size={18} color="#FFFFFF" />
    </View>
    </>
  );
}

export function TrackingMap({ destination, courier, height = 280, testID = 'tracking-map' }: { destination: GeoPoint; courier?: GeoPoint | null; height?: number; testID?: string }) {
  const [width, setWidth] = useState(0);
  const [offset, setOffset] = useState(0);
  const points = courier ? [destination, courier] : [destination];
  const zoom = Math.max(4, Math.min(17, fitZoom(points, width || 320, height) + offset));
  const px = points.map((p) => project(p, zoom));
  const centre = { x: px.reduce((s, p) => s + p.x, 0) / px.length, y: px.reduce((s, p) => s + p.y, 0) / px.length };
  const left = centre.x - width / 2, top = centre.y - height / 2;
  const tiles: { key: string; x: number; y: number; uri: string }[] = [];
  if (width > 0) {
    for (let tx = Math.floor(left / TILE); tx <= Math.floor((left + width) / TILE); tx++) {
      for (let ty = Math.floor(top / TILE); ty <= Math.floor((top + height) / TILE); ty++) {
        tiles.push({ key: `${zoom}/${tx}/${ty}`, x: tx * TILE - left, y: ty * TILE - top, uri: `https://tile.openstreetmap.org/${zoom}/${tx}/${ty}.png` });
      }
    }
  }
  const km = courier ? distanceKm(courier, destination) : null;
  const summary = km === null ? 'Carte : ville de destination' : `Carte de suivi : livreur à ${decimal(km.toFixed(1))} km de la destination`;
  return (
    <View style={{ gap: spacing.xs }}>
      <View testID={testID} accessibilityRole="image" accessibilityLabel={t(summary)} onLayout={(e) => setWidth(Math.round(e.nativeEvent.layout.width))}
        style={{ height, width: '100%', overflow: 'hidden', borderRadius: radii.md, borderWidth: borders.thin, borderColor: colors.border, backgroundColor: colors.surfaceAlt }}>
        {tiles.map((tile) => <Tile key={tile.key} uri={tile.uri} x={tile.x} y={tile.y} />)}
        {width > 0 && courier ? (() => {                    // trajet restant : ligne pointillée du livreur à la destination
          const a = { x: px[1].x - left, y: px[1].y - top }, b = { x: px[0].x - left, y: px[0].y - top };
          const len = Math.hypot(b.x - a.x, b.y - a.y);
          if (len < 6) return null;
          return <View pointerEvents="none" testID={`${testID}-route`} style={{ position: 'absolute', left: (a.x + b.x) / 2 - len / 2, top: (a.y + b.y) / 2 - 1.5, width: len, height: 0, borderTopWidth: 3, borderStyle: 'dashed', borderColor: '#B4530A',
            transform: [{ rotate: `${Math.atan2(b.y - a.y, b.x - a.x)}rad` }] }} />;
        })() : null}
        {width > 0 ? <Marker testID={`${testID}-destination`} x={px[0].x - left} y={px[0].y - top} icon="home" color="#0B4F3A" label="Destination (centre de la ville)" tag="Vous" tagSide="left" /> : null}
        {width > 0 && courier ? <Marker testID={`${testID}-courier`} x={px[1].x - left} y={px[1].y - top} icon="bicycle" color="#B4530A" label="Livreur" tag="Livreur" tagSide="right" /> : null}
        <View style={{ position: 'absolute', right: spacing.xs, top: spacing.xs, gap: spacing.xs }}>
          {([[1, 'add', 'Zoomer'], [-1, 'remove', 'Dézoomer']] as const).map(([step, icon, label]) => (
            <Pressable key={label} testID={`${testID}-zoom-${step > 0 ? 'in' : 'out'}`} accessibilityRole="button" accessibilityLabel={t(label)} onPress={() => setOffset((o) => o + step)}
              style={{ width: 40, height: 40, borderRadius: radii.md, backgroundColor: '#FFFFFF', alignItems: 'center', justifyContent: 'center', borderWidth: borders.thin, borderColor: '#0B4F3A55' }}>
              <Ionicons name={icon} size={20} color="#10231C" />
            </Pressable>
          ))}
        </View>
      </View>
      <View testID={`${testID}-legend`} style={{ flexDirection: 'row', gap: spacing.md, flexWrap: 'wrap', alignItems: 'center' }}>
        <Text variant="caption">🏠 {t('Vous (centre de votre ville)')}</Text>
        {courier ? <Text variant="caption">🚴 {t('Livreur')}{km !== null ? ` · ${km < 0.1 ? t('arrivé à destination') : `${decimal(km.toFixed(1))} km`}` : ''}</Text> : <Text variant="caption" muted>{t('Le livreur apparaîtra dès qu’il partage sa position')}</Text>}
      </View>
      <Pressable accessibilityRole="link" onPress={() => void Linking.openURL('https://www.openstreetmap.org/copyright')} style={{ alignSelf: 'flex-end', minHeight: 24, justifyContent: 'center' }}>
        <Text variant="caption" muted>© OpenStreetMap contributors</Text>
      </Pressable>
    </View>
  );
}

/** Bloc d'informations de livraison sous la carte : phase (préparation, livreur affecté, en route, livré), livreur affecté, et ARRIVÉE ESTIMÉE (distance restante à vol d'oiseau, vitesse moyenne affichée). */
export function DeliveryInfo({ state, courierName, courier, destination, testID = 'delivery-info' }: { state?: string | null; courierName?: string | null; courier?: GeoPoint | null; destination?: GeoPoint | null; testID?: string }) {
  const phase = deliveryPhase(state, courierName);
  const km = courier && destination ? distanceKm(courier, destination) : null;
  const eta = km !== null && phase.key === 'onTheWay' ? etaMinutes(km) : null;
  return (
    <View testID={testID} style={{ gap: spacing.xs, borderWidth: borders.thin, borderColor: colors.border, borderRadius: radii.md, padding: spacing.md, backgroundColor: colors.surfaceAlt }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm }}>
        <Ionicons name={phase.key === 'preparing' ? 'home' : phase.key === 'delivered' ? 'checkmark-circle' : 'bicycle'} size={20} color={phase.key === 'preparing' ? '#0B4F3A' : '#B4530A'} />
        <Text variant="small" testID={`${testID}-phase`} style={{ flexShrink: 1, fontWeight: '700' }}>{t(phase.text)}</Text>
      </View>
      {courierName && phase.key !== 'preparing' ? <Text variant="small" testID={`${testID}-courier`}>{t('Livreur')} : {courierName}</Text> : null}
      {eta !== null && km !== null ? (
        <Text variant="small" testID={`${testID}-eta`}>{t('Arrivée estimée')} : ~{eta} min ({t('vers')} {etaClock(eta)}) · {decimal(km.toFixed(1))} km {t('restants à vol d’oiseau')}</Text>
      ) : phase.key === 'assigned' ? <Text variant="small" muted testID={`${testID}-wait`}>{t('L’heure d’arrivée sera estimée dès que le livreur aura pris le colis et partagé sa position.')}</Text> : null}
      {eta !== null ? <Text variant="caption" muted>{t('Estimation à')} {ETA_SPEED_KMH} km/h en ville ; {t('elle varie avec la circulation. Ce n’est pas un engagement.')}</Text> : null}
    </View>
  );
}
