/**
 * Effets visuels de l'identité ReLoop — React Native PUR (même code sur iOS, Android et web, via react-native-web) : aucune balise HTML, aucun CSS, aucune feuille injectée.
 *
 *  - ThermalSurface : dégradé « thermique » (jade profond → menthe → ambre) réservé à l'accueil ; décor, jamais un indicateur de stock, de température ou d'alerte.
 *  - FlutedGlass    : verre strié (fines stries verticales sur fond ivoire OPAQUE) : le texte et les commandes gardent un fond de contraste stable.
 *  - Caustics       : reflets lumineux doux, STATIQUES, dans un coin décoratif (jamais au-dessus de références, prix, tableaux, formulaires ou photos techniques).
 *  - BlueprintGrid  : trame technique discrète (plan industriel) ; aucun trait n'est une cote ni un dessin réel.
 * Aucun effet n'est animé. Différences assumées avec l'ancienne version CSS : pas de flou d'arrière-plan, pas de fondu « soft-light », pas de trame fine de 24 px
 * (grille de 120 px seulement), pas de repli automatique en « contraste forcé » du navigateur — le verre est déjà opaque et les décors sont ignorés des lecteurs d'écran.
 */
import React, { useState } from 'react';
import { View, type LayoutChangeEvent, type ViewStyle } from 'react-native';
import { colors, gradients } from '@reloop/design-tokens';

type Box = { children?: React.ReactNode; style?: ViewStyle | ViewStyle[]; testID?: string; label?: string };

const FILL = { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0 } as const;
/** Dégradé linéaire : `backgroundImage` du cœur de React Native (Android, iOS) ; react-native-web le transmet tel quel au CSS. Aucun module natif ajouté. */
const gradient = (css: string) => ({ backgroundImage: css } as unknown as ViewStyle);
const HIDDEN = { 'aria-hidden': true, accessibilityElementsHidden: true, importantForAccessibility: 'no-hide-descendants' } as const;   // décor : ignoré de VoiceOver, TalkBack et des lecteurs d'écran du web

/** Largeur/hauteur mesurées, pour répartir les traits d'un décor. */
function useSize() {
  const [size, setSize] = useState({ w: 0, h: 0 });
  return { size, onLayout: (e: LayoutChangeEvent) => { const { width, height } = e.nativeEvent.layout; setSize((s) => (Math.abs(s.w - width) < 1 && Math.abs(s.h - height) < 1 ? s : { w: width, h: height })); } };
}

export function ThermalSurface({ children, style, testID }: Box) {
  const t = gradients.thermal;
  return (
    <View testID={testID} style={[{ position: 'relative', overflow: 'hidden', backgroundColor: t[1] }, style as ViewStyle]}>
      <View pointerEvents="none" style={[FILL, gradient(`linear-gradient(105deg, ${t[0]} 0%, ${t[1]} 40%, ${t[2]} 78%, ${t[3]} 100%)`)]} {...HIDDEN} />
      <View pointerEvents="none" style={[FILL, gradient(`linear-gradient(135deg, rgba(242,169,59,0) 35%, ${t[4]} 100%)`)]} {...HIDDEN} />
      {children}
    </View>
  );
}

export function FlutedGlass({ children, style, testID }: Box) {
  const { size, onLayout } = useSize();
  const count = Math.min(80, Math.floor(size.w / 12));
  return (
    <View testID={testID} onLayout={onLayout}
      style={[{ position: 'relative', overflow: 'hidden', backgroundColor: colors.surface, borderWidth: 1, borderColor: 'rgba(255,255,255,0.7)', shadowColor: '#082E23', shadowOpacity: 0.25, shadowRadius: 18, shadowOffset: { width: 0, height: 10 }, elevation: 3 }, style as ViewStyle]}>
      <View pointerEvents="none" style={FILL} {...HIDDEN}>
        {Array.from({ length: count }, (_, i) => <View key={i} style={{ position: 'absolute', top: 0, bottom: 0, left: i * 12, width: 2, backgroundColor: 'rgba(110,140,125,0.16)' }} />)}
      </View>
      {children}
    </View>
  );
}

/** Calque décoratif à poser DANS un conteneur positionné : ignoré par les technologies d'assistance. */
export function Caustics({ style, testID }: Omit<Box, 'children'>) {
  const blob = (left: string, top: string, w: string, h: string, alpha: number, tint = '255,255,255') => (
    <View key={`${left}${top}`} style={{ position: 'absolute', left: left as `${number}%`, top: top as `${number}%`, width: w as `${number}%`, height: h as `${number}%`, borderRadius: 999, backgroundColor: `rgba(${tint},${alpha})` }} />
  );
  return (
    <View testID={testID} pointerEvents="none" {...HIDDEN} style={[FILL, style as ViewStyle]}>
      {blob('8%', '14%', '40%', '32%', 0.18)}
      {blob('42%', '40%', '26%', '40%', 0.12)}
      {blob('64%', '6%', '34%', '24%', 0.2, '191,232,207')}
      {blob('20%', '70%', '22%', '30%', 0.1)}
    </View>
  );
}

export function BlueprintGrid({ children, style, testID }: Box) {
  const { size, onLayout } = useSize();
  const cols = Math.min(40, Math.ceil(size.w / 120));
  const rows = Math.min(60, Math.ceil(size.h / 120));
  const line = 'rgba(11,86,64,0.13)';
  return (
    <View testID={testID} onLayout={onLayout} style={[{ position: 'relative', backgroundColor: colors.bg }, style as ViewStyle]}>
      <View pointerEvents="none" style={FILL} {...HIDDEN}>
        {Array.from({ length: cols }, (_, i) => <View key={`c${i}`} style={{ position: 'absolute', top: 0, bottom: 0, left: i * 120, width: 1, backgroundColor: line }} />)}
        {Array.from({ length: rows }, (_, i) => <View key={`r${i}`} style={{ position: 'absolute', left: 0, right: 0, top: i * 120, height: 1, backgroundColor: line }} />)}
      </View>
      {children}
    </View>
  );
}
