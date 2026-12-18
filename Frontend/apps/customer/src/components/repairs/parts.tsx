/**
 * Briques visuelles du formulaire « Nouvelle demande » : bouton jade, carte sélectionnable (radio / case), puce supprimable, étapes, champ, grille, en-tête.
 * Palette locale (`theme.ts`) ; mouvements courts (≤ 240 ms) supprimés si l'utilisateur réduit les animations ; chaque contrôle est atteignable et activable au clavier,
 * avec un nom accessible et un état (coché, développé, occupé) lisible par un lecteur d'écran.
 */
import React, { useId, useState } from 'react';
import { ActivityIndicator, Image, Platform, Pressable, StyleSheet, TextInput, View, useWindowDimensions, type StyleProp, type TextInputProps, type ViewStyle } from 'react-native';
import Animated, { FadeIn, FadeOut, LinearTransition, ZoomIn, useReducedMotion } from 'react-native-reanimated';
import Svg, { Defs, LinearGradient, Rect, Stop } from 'react-native-svg';
import { Ionicons } from '@expo/vector-icons';
import { motion, radii, spacing, typography } from '@reloop/design-tokens';
import { ProductArt, Text, t } from '@reloop/ui';
import { jade } from './theme';
import { STEPS, type Category, type Step } from '../../services/repairsRules';

const web = Platform.OS === 'web';
export const serif = Platform.select({ web: 'Georgia, "Times New Roman", serif', ios: 'Georgia', default: 'serif' });
const ring: ViewStyle = web ? ({ outlineStyle: 'solid', outlineWidth: 3, outlineColor: jade.focus, outlineOffset: 2 } as unknown as ViewStyle) : {};
/**
 * Équivalent de :focus-visible : l'anneau de focus n'apparaît que si le dernier geste est un appui de touche (Tab, flèches…), pas après un clic de souris ou un toucher.
 * Les champs de saisie gardent toujours leur bordure de focus.
 */
let keyboardModality = true;
if (web && typeof document !== 'undefined') {
  document.addEventListener('keydown', () => { keyboardModality = true; }, true);
  document.addEventListener('pointerdown', () => { keyboardModality = false; }, true);
}
export const isKeyboardFocus = () => keyboardModality;
const css = (o: Record<string, string | number>) => (web ? (o as unknown as ViewStyle) : null);

/** Illustrations : recadrages des maquettes fournies (pièces et machine), à titre INDICATIF ; l'accessoire n'en a pas, on garde l'illustration générée. */
const IMAGES: Partial<Record<Category, number>> = {
  PUMP: require('../../../assets/repairs/pump.png'),
  ELECTRONIC_BOARD: require('../../../assets/repairs/board.png'),
  MOTOR: require('../../../assets/repairs/motor.png'),
  SENSOR: require('../../../assets/repairs/sensor.png'),
};
export const MACHINE_IMAGE: number = require('../../../assets/repairs/machine.png');

export const CATEGORY_ICON: Record<Category, keyof typeof Ionicons.glyphMap> = {
  PUMP: 'water-outline', ELECTRONIC_BOARD: 'hardware-chip-outline', MOTOR: 'cog-outline', SENSOR: 'speedometer-outline', ACCESSORY: 'construct-outline',
};

/** Image décorative d'une catégorie : le nom de la carte porte le sens, l'image est masquée aux lecteurs d'écran. */
export function CategoryImage({ category, size = 76 }: { category: Category; size?: number }) {
  const src = IMAGES[category];
  return (
    <View aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ width: size, height: size * 0.82, alignItems: 'center', justifyContent: 'center' }}>
      {src ? <Image source={src} resizeMode="contain" style={{ width: '100%', height: '100%' }} /> : <ProductArt category={category} seed={1} height={size * 0.82} radius={radii.md} label="" />}
    </View>
  );
}

/** Icône d'équipement par secteur : la boutique couvre l'automobile, l'aéronautique, le ferroviaire, l'industrie… pas seulement les machines à café. */
export const SECTOR_ICON: Record<string, keyof typeof Ionicons.glyphMap> = {
  AUTOMOTIVE: 'car-sport', AERONAUTICS: 'airplane', RAIL: 'train', INDUSTRIAL: 'construct', MARITIME: 'boat', AGRICULTURE: 'leaf', CONSTRUCTION: 'hammer', HOME_APPLIANCES: 'home', OTHER: 'cog',
};
const COFFEE = /caf[eé]|espresso|brew|barista|cappuccino/i;

/** Illustration de l'équipement : la photo de machine à café seulement pour un modèle de machine à café ; sinon l'icône du secteur choisi (ou un engrenage). */
export function MachineImage({ width = 96, sector, model }: { width?: number; sector?: string | null; model?: string | null }) {
  if (model && COFFEE.test(model)) return <CoffeeMachineImage width={width} />;
  const icon = SECTOR_ICON[sector ?? ''] ?? 'cog';
  const size = Math.round(width * 0.62);
  return (
    <View aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants" testID="equipment-icon" style={{ width, height: width * 0.65, alignItems: 'center', justifyContent: 'center' }}>
      <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: '#DDEFE6', alignItems: 'center', justifyContent: 'center' }}><Ionicons name={icon} size={Math.round(size * 0.56)} color="#0B4F3A" /></View>
    </View>
  );
}

function CoffeeMachineImage({ width = 96 }: { width?: number }) {
  return (
    <View aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ width, height: width * 0.65 }}>
      <Image source={MACHINE_IMAGE} resizeMode="contain" style={{ width: '100%', height: '100%' }} />
    </View>
  );
}

// ---- boutons ---------------------------------------------------------------------------------------------------------------
export function JadeButton({ label, onPress, variant = 'solid', loading, disabled, icon, iconRight, testID, accessibilityLabel, style }: {
  label: string; onPress?: () => void; variant?: 'solid' | 'outline' | 'ghost'; loading?: boolean; disabled?: boolean; icon?: keyof typeof Ionicons.glyphMap; iconRight?: keyof typeof Ionicons.glyphMap;
  testID?: string; accessibilityLabel?: string; style?: StyleProp<ViewStyle>;
}) {
  const reduce = useReducedMotion();
  const [focus, setFocus] = useState(false);
  const [hover, setHover] = useState(false);
  const inactive = !!(disabled || loading);
  const solid = variant === 'solid';
  const fg = solid ? jade.onJade : jade.jade;
  return (
    <Pressable
      testID={testID} accessibilityRole="button" accessibilityLabel={accessibilityLabel ?? label} aria-busy={!!loading} aria-disabled={inactive}
      disabled={inactive} onPress={onPress} onFocus={() => setFocus(isKeyboardFocus())} onBlur={() => setFocus(false)}
      {...(web ? ({ onHoverIn: () => setHover(true), onHoverOut: () => setHover(false) } as object) : {})}
      style={({ pressed }) => [
        { minHeight: 48, paddingHorizontal: spacing.xl, borderRadius: radii.md + 2, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: spacing.sm,
          backgroundColor: !solid ? (hover ? jade.jadeSoft : 'transparent') : disabled ? '#C9CFC9' : pressed || hover ? jade.jadeDark : jade.jade,
          borderWidth: solid ? 0 : 1, borderColor: variant === 'outline' ? (hover ? jade.jade : '#9DB5A8') : 'transparent', opacity: loading ? 0.85 : 1, transform: [{ scale: pressed && !reduce ? 0.985 : 1 }] },
        css({ transitionProperty: 'background-color, border-color, transform', transitionDuration: reduce ? '0ms' : `${motion.fast}ms`, cursor: inactive ? 'not-allowed' : 'pointer' }),
        focus ? ring : null, style,
      ]}>
      {loading ? <ActivityIndicator color={fg} size="small" /> : icon ? <Ionicons name={icon} size={18} color={fg} /> : null}
      <Text style={{ color: disabled ? '#4B554F' : fg, fontWeight: typography.weight.bold, fontSize: typography.size.md }}>{label}</Text>
      {iconRight && !loading ? <Ionicons name={iconRight} size={18} color={fg} /> : null}
    </Pressable>
  );
}

// ---- carte sélectionnable ------------------------------------------------------------------------------------------------
/**
 * Carte à choix unique (`radio`) ou multiple (`checkbox`). Sélection : bordure jade + coche qui apparaît (zoom 180 ms) ; sans animation si l'utilisateur les réduit.
 * Au clavier : Tab pour atteindre, Espace ou Entrée pour (dé)sélectionner (traité par react-native-web sur un Pressable).
 */
export function SelectableCard({ label, sublabel, selected, onPress, role = 'radio', media, testID, accessibilityLabel, disabled, stacked, compact }: {
  label: string; sublabel?: string; selected: boolean; onPress: () => void; role?: 'radio' | 'checkbox'; media?: React.ReactNode; testID?: string; accessibilityLabel?: string; disabled?: boolean;
  /** Image au-dessus du nom (téléphone) ; `compact` : ligne basse sans image (liste des pièces complémentaires). */
  stacked?: boolean; compact?: boolean;
}) {
  const reduce = useReducedMotion();
  const [focus, setFocus] = useState(false);
  const [hover, setHover] = useState(false);
  return (
    <Pressable
      testID={testID} accessibilityRole={role} accessibilityLabel={accessibilityLabel ?? label} aria-checked={selected} aria-disabled={!!disabled}
      disabled={disabled} onPress={onPress} onFocus={() => setFocus(isKeyboardFocus())} onBlur={() => setFocus(false)}
      // react-native-web n'active au clavier que les rôles « button » et « link » : Espace et Entrée sont donc traités ici pour les rôles radio / checkbox.
      {...(web ? ({ onHoverIn: () => setHover(true), onHoverOut: () => setHover(false), onKeyDown: (e: { key: string; preventDefault: () => void }) => { if (!disabled && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onPress(); } } } as object) : {})}
      style={({ pressed }) => [
        { minHeight: compact ? 56 : stacked ? 140 : 84, borderRadius: radii.lg, padding: compact ? spacing.sm + 4 : spacing.md, flexDirection: stacked ? 'column' : 'row', alignItems: 'center', gap: stacked ? spacing.sm : spacing.md, backgroundColor: selected ? jade.jadeSoft : jade.surface,
          borderWidth: selected ? 2 : 1, borderColor: selected ? jade.lineSelected : hover ? '#9DB5A8' : jade.line, opacity: disabled ? 0.55 : 1, transform: [{ scale: pressed && !reduce ? 0.99 : 1 }] },
        css({ transitionProperty: 'border-color, background-color, transform', transitionDuration: reduce ? '0ms' : `${motion.fast + 60}ms`, cursor: disabled ? 'not-allowed' : 'pointer' }),
        focus ? ring : null,
      ]}>
      {media}
      {media && !stacked ? <View style={{ width: 1, alignSelf: 'stretch', backgroundColor: jade.line, marginVertical: spacing.xs }} /> : null}
      <View style={{ flex: stacked ? undefined : 1, gap: 2, alignItems: stacked ? 'center' : 'flex-start' }}>
        <Text style={{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: compact ? typography.size.md : typography.size.lg, lineHeight: 24, textAlign: stacked ? 'center' : 'left', paddingRight: stacked || compact ? 0 : spacing.lg }}>{label}</Text>
        {sublabel ? <Text variant="caption" muted style={{ textAlign: stacked ? 'center' : 'left' }}>{sublabel}</Text> : null}
      </View>
      {selected ? (
        <Animated.View testID={testID ? `${testID}-check` : undefined} entering={reduce ? undefined : ZoomIn.duration(motion.favorite)} accessibilityElementsHidden importantForAccessibility="no"
          style={{ position: 'absolute', top: spacing.sm, right: spacing.sm, width: 24, height: 24, borderRadius: 12, backgroundColor: jade.jade, alignItems: 'center', justifyContent: 'center' }}>
          <Ionicons name="checkmark" size={16} color={jade.onJade} />
        </Animated.View>
      ) : null}
    </Pressable>
  );
}

// ---- puce supprimable ------------------------------------------------------------------------------------------------------
export function Chip({ label, onRemove, testID }: { label: string; onRemove: () => void; testID?: string }) {
  const reduce = useReducedMotion();
  const [focus, setFocus] = useState(false);
  return (
    <Animated.View entering={reduce ? undefined : FadeIn.duration(motion.fast)} exiting={reduce ? undefined : FadeOut.duration(motion.fast)} layout={reduce ? undefined : LinearTransition.duration(motion.fast)}>
      <Pressable testID={testID} accessibilityRole="button" accessibilityLabel={t(`Retirer ${label}`)} onPress={onRemove} onFocus={() => setFocus(isKeyboardFocus())} onBlur={() => setFocus(false)}
        style={[{ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: spacing.sm, paddingHorizontal: spacing.lg, borderRadius: radii.pill, backgroundColor: jade.jadeSoft, borderWidth: 1, borderColor: '#BFD9CA' }, css({ cursor: 'pointer' }), focus ? ring : null]}>
        <Text style={{ color: jade.jadeDark, fontWeight: typography.weight.medium }}>{label}</Text>
        <Ionicons name="close" size={16} color={jade.jadeDark} />
      </Pressable>
    </Animated.View>
  );
}

// ---- étapes ------------------------------------------------------------------------------------------------------------------------
export function StepNav({ step, canGo, onGo }: { step: Step; canGo: (s: Step) => boolean; onGo: (s: Step) => void }) {
  const { width } = useWindowDimensions();
  const narrow = width < 560;
  return (
    <View role="navigation" accessibilityLabel={t('Étapes de la demande')} testID="rf-steps" style={{ flexDirection: 'row', alignItems: narrow ? 'flex-start' : 'center', gap: spacing.sm }}>
      {STEPS.map(({ step: n, label }, i) => {
        const done = n < step; const current = n === step; const reachable = !current && canGo(n);
        const state = current ? 'étape en cours' : done ? 'terminée' : 'à venir';
        return (
          <React.Fragment key={n}>
            <StepNode n={n} label={label} done={done} current={current} narrow={narrow} reachable={reachable} onPress={() => onGo(n)} a11y={`Étape ${n} sur 3 : ${label}, ${state}`} />
            {i < STEPS.length - 1 ? <View aria-hidden style={{ flex: 1, height: 2, marginTop: narrow ? 17 : 0, borderRadius: 1, backgroundColor: n < step ? jade.jade : jade.line }} /> : null}
          </React.Fragment>
        );
      })}
    </View>
  );
}

function StepNode({ n, label, done, current, narrow, reachable, onPress, a11y }: { n: Step; label: string; done: boolean; current: boolean; narrow: boolean; reachable: boolean; onPress: () => void; a11y: string }) {
  const [focus, setFocus] = useState(false);
  const circle = (
    <View style={{ width: 36, height: 36, borderRadius: 18, alignItems: 'center', justifyContent: 'center', backgroundColor: current ? jade.jade : done ? jade.jadeSoft : jade.surface, borderWidth: current ? 0 : 1, borderColor: done ? jade.jade : jade.line }}>
      {done ? <Ionicons name="checkmark" size={18} color={jade.jade} /> : <Text style={{ color: current ? jade.onJade : jade.inkMuted, fontWeight: typography.weight.bold }}>{n}</Text>}
    </View>
  );
  const text = <Text style={{ color: current || done ? jade.ink : jade.inkMuted, fontWeight: current ? typography.weight.bold : typography.weight.medium, fontSize: narrow ? typography.size.sm : typography.size.md }}>{label}</Text>;
  return (
    <Pressable testID={`rf-step-${n}`} accessibilityRole="button" accessibilityLabel={a11y} aria-current={current ? 'step' : undefined} aria-disabled={!reachable}
      disabled={!reachable} onPress={onPress} onFocus={() => setFocus(isKeyboardFocus())} onBlur={() => setFocus(false)}
      style={[{ flexDirection: narrow ? 'column' : 'row', alignItems: 'center', gap: spacing.sm, paddingVertical: 2, paddingHorizontal: narrow ? 0 : spacing.sm, borderRadius: radii.pill, minWidth: narrow ? 64 : undefined, backgroundColor: current && !narrow ? jade.jadeSoft : 'transparent' }, css({ cursor: reachable ? 'pointer' : 'default' }), focus ? ring : null]}>
      {circle}{text}
    </Pressable>
  );
}

// ---- champ de saisie ---------------------------------------------------------------------------------------------------------------
export function JadeField({ label, invalid, style, inputRef, ...rest }: { label: string; invalid?: boolean; editable?: boolean; inputRef?: (r: unknown) => void } & TextInputProps) {
  const [focus, setFocus] = useState(false);
  const id = useId();
  return (
    <View style={{ gap: spacing.xs }}>
      <Text variant="small" nativeID={id} style={{ fontWeight: typography.weight.medium }}>{label}</Text>
      <TextInput ref={inputRef as never} accessibilityLabel={t(label)} aria-invalid={invalid || undefined} placeholderTextColor={jade.inkMuted} {...rest}
        onFocus={(e) => { setFocus(true); rest.onFocus?.(e); }} onBlur={(e) => { setFocus(false); rest.onBlur?.(e); }}
        style={[{ minHeight: 48, borderRadius: radii.md, borderWidth: focus || invalid ? 2 : 1, borderColor: invalid ? jade.danger : focus ? jade.focus : jade.line, backgroundColor: jade.surface, color: jade.ink, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, fontSize: typography.size.md },
          web ? ({ outlineStyle: 'none' } as object) : null, style]} />
    </View>
  );
}

// ---- grille et en-tête ---------------------------------------------------------------------------------------------------------
/** Grille à N colonnes sans mesure : chaque cellule fait 100/N % avec une gouttière par marges (compatible web et natif). */
export function Grid({ columns, gap = spacing.md, children }: { columns: number; gap?: number; children: React.ReactNode }) {
  const items = React.Children.toArray(children);
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', margin: -gap / 2 }}>
      {items.map((c, i) => <View key={i} style={{ width: `${100 / columns}%`, padding: gap / 2 }}>{c}</View>)}
    </View>
  );
}

/** Dégradé léger (ivoire → menthe) dessiné en SVG : aucune dépendance ajoutée, aucun fichier. */
export function GradientBackdrop() {
  const id = useId().replace(/:/g, '');
  return (
    <Svg style={StyleSheet.absoluteFill} width="100%" height="100%" preserveAspectRatio="none" aria-hidden>
      <Defs>
        <LinearGradient id={`g${id}`} x1="0" y1="0" x2="1" y2="0.4">
          <Stop offset="0" stopColor={jade.ivory} /><Stop offset="0.55" stopColor={jade.jadeMist} /><Stop offset="1" stopColor="#D7EBDF" />
        </LinearGradient>
      </Defs>
      <Rect width="100%" height="100%" fill={`url(#g${id})`} />
    </Svg>
  );
}

/** Message d'erreur de champ, annoncé par les lecteurs d'écran. */
export function FieldError({ children, testID }: { children?: React.ReactNode; testID?: string }) {
  if (!children) return null;
  return <Text testID={testID} accessibilityRole="alert" accessibilityLiveRegion="polite" variant="small" style={{ color: jade.danger, fontWeight: typography.weight.medium }}>{children}</Text>;
}
