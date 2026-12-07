/**
 * Illustrations de produits GÉNÉRÉES (SVG), une par catégorie, déclinées par produit (teinte déterministe). Aucun fichier externe, aucune photo,
 * aucune marque : ce sont des visuels INDICATIFS (le catalogue ne contient pas de photos libres de droits) et ils sont annoncés comme tels
 * aux lecteurs d'écran. Remplacer par de vraies photos ne demande que de changer ce composant.
 */
import React, { useId } from 'react';
import { View } from 'react-native';
import Svg, { Circle, Defs, G, LinearGradient, Path, Rect, Stop } from 'react-native-svg';
import { colors, gradients } from '@reloop/design-tokens';

const PAIRS: [string, string][] = [['#0F6B4F', '#0A4A38'], ['#0B6B5E', '#134E4A'], ['#2F6F5E', '#16352C'], ['#2563EB', '#1E3A8A'], ['#0E7490', '#164E63'], ['#3F7D58', '#1D3B2A'], ['#047857', '#064E3B'], ['#9F1239', '#4C0519']];
const LABEL: Record<string, string> = { PUMP: 'pompe', ELECTRONIC_BOARD: 'carte électronique', MOTOR: 'moteur', SENSOR: 'capteur', ACCESSORY: 'accessoire' };

export function ProductArt({ category, seed = 0, height = 140, radius = 12, testID, label }: { category: string; seed?: number; height?: number | string; radius?: number; testID?: string; label?: string }) {
  const id = useId().replace(/:/g, '');
  const [a, b] = PAIRS[Math.abs(seed) % PAIRS.length];
  const tilt = ((Math.abs(seed) * 37) % 21) - 10;
  return (
    <View testID={testID} accessible accessibilityRole="image" accessibilityLabel={label ?? `Illustration indicative : ${LABEL[category] ?? 'pièce'}`}
      style={{ width: '100%', height: height as number, borderRadius: radius, overflow: 'hidden' }}>
      <Svg width="100%" height="100%" viewBox="0 0 200 150" preserveAspectRatio="xMidYMid slice">
        <Defs>
          <LinearGradient id={`bg${id}`} x1="0" y1="0" x2="1" y2="1"><Stop offset="0" stopColor={a} /><Stop offset="1" stopColor={b} /></LinearGradient>
          <LinearGradient id={`sh${id}`} x1="0" y1="0" x2="0" y2="1"><Stop offset="0" stopColor="#FFFFFF" stopOpacity={0.95} /><Stop offset="1" stopColor="#FFFFFF" stopOpacity={0.62} /></LinearGradient>
        </Defs>
        <Rect width="200" height="150" fill={`url(#bg${id})`} />
        <Circle cx="170" cy="22" r="46" fill="#FFFFFF" fillOpacity={0.07} />
        <Circle cx="24" cy="132" r="38" fill="#FFFFFF" fillOpacity={0.06} />
        {Array.from({ length: 5 }, (_, i) => <Circle key={i} cx={20 + i * 40} cy={14} r={1.6} fill="#FFFFFF" fillOpacity={0.35} />)}
        <G transform={`rotate(${tilt} 100 78)`}>{shape(category, `url(#sh${id})`)}</G>
      </Svg>
    </View>
  );
}

function shape(category: string, fill: string) {
  switch (category) {
    case 'PUMP': // corps de pompe : volute, orifices d'entrée et de sortie, boulons
      return (
        <G>
          <Rect x="22" y="62" width="40" height="18" rx="5" fill={fill} /><Rect x="138" y="40" width="40" height="18" rx="5" fill={fill} />
          <Circle cx="100" cy="82" r="44" fill={fill} /><Circle cx="100" cy="82" r="30" fill="#000" fillOpacity={0.16} />
          <Path d="M100 82 m-18 0 a18 18 0 1 1 18 18 a12 12 0 1 1 -12 -12" stroke="#FFFFFF" strokeWidth="4" fill="none" strokeLinecap="round" />
          {[0, 60, 120, 180, 240, 300].map((d) => <Circle key={d} cx={100 + 38 * Math.cos((d * Math.PI) / 180)} cy={82 + 38 * Math.sin((d * Math.PI) / 180)} r="3" fill="#000" fillOpacity={0.3} />)}
        </G>
      );
    case 'ELECTRONIC_BOARD': // circuit imprimé : pistes, puces, plots
      return (
        <G>
          <Rect x="34" y="30" width="132" height="92" rx="9" fill={fill} />
          {[48, 64, 80, 96, 112].map((y) => <Path key={y} d={`M44 ${y} H${84 + (y % 3) * 18} L${96 + (y % 3) * 18} ${y - 8} H156`} stroke="#0F766E" strokeOpacity={0.55} strokeWidth="2" fill="none" />)}
          <Rect x="70" y="56" width="34" height="34" rx="4" fill="#0F172A" fillOpacity={0.78} /><Rect x="116" y="50" width="22" height="16" rx="3" fill="#0F172A" fillOpacity={0.6} />
          <Rect x="116" y="78" width="30" height="12" rx="3" fill="#0F172A" fillOpacity={0.5} />
          {[0, 1, 2, 3, 4].map((i) => <Rect key={i} x={74 + i * 6.5} y="52" width="3" height="4" fill="#0F172A" fillOpacity={0.6} />)}
          {[44, 156].flatMap((x) => [36, 114].map((y) => <Circle key={`${x}${y}`} cx={x} cy={y} r="3.5" fill="#000" fillOpacity={0.25} />))}
        </G>
      );
    case 'MOTOR': // moteur : corps cylindrique à ailettes, arbre
      return (
        <G>
          <Rect x="30" y="56" width="22" height="12" rx="3" fill="#FFFFFF" fillOpacity={0.55} transform="translate(0 8)" />
          <Rect x="48" y="40" width="96" height="62" rx="12" fill={fill} />
          {[58, 70, 82, 94, 106, 118, 130].map((x) => <Rect key={x} x={x} y="42" width="3" height="58" rx="1.5" fill="#000" fillOpacity={0.16} />)}
          <Rect x="144" y="52" width="20" height="38" rx="5" fill={fill} /><Rect x="164" y="66" width="22" height="10" rx="3" fill="#FFFFFF" fillOpacity={0.7} />
          <Rect x="60" y="104" width="72" height="8" rx="3" fill="#FFFFFF" fillOpacity={0.4} />
        </G>
      );
    case 'SENSOR': // sonde et ondes
      return (
        <G>
          <Rect x="52" y="66" width="86" height="18" rx="9" fill={fill} /><Rect x="130" y="62" width="26" height="26" rx="8" fill={fill} />
          <Circle cx="44" cy="75" r="10" fill={fill} />
          {[14, 26, 38].map((r, i) => <Path key={r} d={`M${160 + i * 2} ${75 - r} a${r} ${r} 0 0 1 0 ${2 * r}`} stroke="#FFFFFF" strokeOpacity={0.85 - i * 0.2} strokeWidth="3.5" fill="none" strokeLinecap="round" />)}
          <Rect x="70" y="86" width="40" height="22" rx="4" fill="#FFFFFF" fillOpacity={0.45} />
        </G>
      );
    default: // accessoire : joint, rondelles, vis
      return (
        <G>
          <Circle cx="82" cy="78" r="40" fill={fill} /><Circle cx="82" cy="78" r="22" fill="#000" fillOpacity={0.2} />
          <Circle cx="138" cy="52" r="20" fill={fill} /><Circle cx="138" cy="52" r="9" fill="#000" fillOpacity={0.2} />
          <Circle cx="140" cy="104" r="14" fill={fill} /><Circle cx="140" cy="104" r="6" fill="#000" fillOpacity={0.2} />
          {[0, 90, 180, 270].map((d) => <Circle key={d} cx={82 + 31 * Math.cos((d * Math.PI) / 180)} cy={78 + 31 * Math.sin((d * Math.PI) / 180)} r="2.6" fill="#FFFFFF" fillOpacity={0.7} />)}
        </G>
      );
  }
}

/** Roue dentée stylisée (chemin SVG fermé) : `teeth` dents de rayon extérieur `ro`, rayon de pied `ri`. */
function gearPath(cx: number, cy: number, ro: number, ri: number, teeth: number): string {
  const step = (Math.PI * 2) / teeth;
  const pts: string[] = [];
  for (let k = 0; k < teeth; k++) {
    const a = k * step;
    for (const [da, r] of [[-0.42, ri], [-0.24, ro], [0.24, ro], [0.42, ri]] as const) pts.push(`${(cx + Math.cos(a + da * step) * r).toFixed(1)} ${(cy + Math.sin(a + da * step) * r).toFixed(1)}`);
  }
  return `M${pts.join(' L')} Z`;
}

/**
 * Grande illustration d'accueil, NEUTRE entre les secteurs (automobile, aéronautique civile, industrie) : une boucle autour de pièces mécaniques stylisées (roues dentées, disque
 * percé) sur un fond jade ; aucune machine précise. Illustration indicative, non photographique.
 */
export function HeroArt({ height = 220, testID }: { height?: number | '100%'; testID?: string }) {
  const id = useId().replace(/:/g, '');
  return (
    <View testID={testID} accessible accessibilityRole="image" accessibilityLabel="Illustration indicative : une boucle autour de pièces mécaniques de réemploi" style={{ width: '100%', height: height as number, overflow: 'hidden' }}>
      <Svg width="100%" height="100%" viewBox="0 0 900 260" preserveAspectRatio="xMaxYMid slice">
        <Defs>
          <LinearGradient id={`h${id}`} x1="0" y1="0" x2="1" y2="1"><Stop offset="0" stopColor={gradients.hero[0]} /><Stop offset="0.6" stopColor={gradients.accent[1]} /><Stop offset="1" stopColor={gradients.hero[1]} /></LinearGradient>
          <LinearGradient id={`m${id}`} x1="0" y1="0" x2="0" y2="1"><Stop offset="0" stopColor="#FFFFFF" stopOpacity={0.97} /><Stop offset="1" stopColor="#CFE9E5" stopOpacity={0.92} /></LinearGradient>
        </Defs>
        <Rect width="900" height="260" fill={`url(#h${id})`} />
        <Circle cx="760" cy="20" r="150" fill="#FFFFFF" fillOpacity={0.05} /><Circle cx="120" cy="250" r="120" fill="#FFFFFF" fillOpacity={0.05} />
        {[[430, 70, 26], [520, 190, 16], [610, 120, 10], [360, 200, 12], [300, 110, 8], [820, 215, 14]].map(([x, y, r], i) => (
          <G key={i}><Circle cx={x} cy={y} r={r} fill="#FFFFFF" fillOpacity={0.12} /><Circle cx={x} cy={y} r={r * 0.45} fill="#FFFFFF" fillOpacity={0.2} /></G>
        ))}
        {/* la « boucle » du réemploi : un anneau en pointillés avec sa pointe de flèche */}
        <Circle cx="735" cy="128" r="112" stroke="#FFFFFF" strokeOpacity={0.4} strokeWidth="3" strokeDasharray="10 9" fill="none" />
        <Path d="M820 62 l16 -4 l-4 17 z" fill="#FFFFFF" fillOpacity={0.55} />
        <G>
          <Path d={gearPath(735, 128, 70, 56, 14)} fill={`url(#m${id})`} />
          <Circle cx="735" cy="128" r="38" fill={colors.accent} fillOpacity={0.3} /><Circle cx="735" cy="128" r="16" fill="#0F172A" fillOpacity={0.55} />
          {[0, 1, 2, 3, 4].map((i) => <Circle key={i} cx={735 + Math.cos((i * 2 * Math.PI) / 5) * 28} cy={128 + Math.sin((i * 2 * Math.PI) / 5) * 28} r="5" fill="#FFFFFF" fillOpacity={0.85} />)}
          <Path d={gearPath(822, 190, 34, 27, 10)} fill={colors.highlight} fillOpacity={0.95} /><Circle cx="822" cy="190" r="9" fill="#0F172A" fillOpacity={0.5} />
          <Circle cx="650" cy="196" r="34" fill="#FFFFFF" fillOpacity={0.9} /><Circle cx="650" cy="196" r="12" fill="#0F172A" fillOpacity={0.45} />
          {[0, 1, 2, 3, 4, 5].map((i) => <Circle key={i} cx={650 + Math.cos((i * Math.PI) / 3) * 22} cy={196 + Math.sin((i * Math.PI) / 3) * 22} r="4" fill={colors.accent} fillOpacity={0.55} />)}
        </G>
      </Svg>
    </View>
  );
}
