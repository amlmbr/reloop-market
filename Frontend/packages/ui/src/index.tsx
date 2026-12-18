/**
 * Composants communs aux deux applications (mobile, web responsive, back-office). Uniquement ce qui est réellement partagé :
 * primitives de mise en page, boutons, badges, états de chargement / vide / erreur, formatage monétaire et dates Europe/Paris.
 * Accessibilité : rôles et libellés, cibles ≥ 44 px, anneau de focus visible au clavier (web), réduction des animations respectée.
 */
import React, { useEffect } from 'react';
import {
  ActivityIndicator, Platform, Pressable, ScrollView, StyleSheet, Text as RNText, TextInput, View,
  type PressableProps, type StyleProp, type TextInputProps, type TextStyle, type ViewStyle,
} from 'react-native';
import Animated, { FadeIn, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withSequence, withTiming } from 'react-native-reanimated';
import { Ionicons } from '@expo/vector-icons';
import { isKeyboardFocus } from './focus';
import { localeTag, t, translateNode, useLang } from './i18n';
import { borders, colors, lightColors, layout, motion, orderStatus, repairStatus, unitStatus, radii, shadows, spacing, status as statusColors, typography, type StatusTone } from '@reloop/design-tokens';

// ---- formatage ------------------------------------------------------------------------------------------------------
/** Montants en centimes entiers -> « 1 234,50 € ». Aucune arithmétique flottante sur les montants. */
export function formatMoney(cents: number, currency = 'EUR'): string {
  return new Intl.NumberFormat(localeTag(), { style: 'currency', currency }).format(cents / 100);
}
/** Dates stockées en UTC, affichées en Europe/Paris. */
export function formatDateTime(iso: string): string {
  return new Intl.DateTimeFormat(localeTag(), { timeZone: 'Europe/Paris', dateStyle: 'medium', timeStyle: 'short' }).format(new Date(iso));
}

// ---- texte ----------------------------------------------------------------------------------------------------------------
type Variant = 'display' | 'title' | 'heading' | 'body' | 'small' | 'caption';
const variants: Record<Variant, TextStyle> = {
  display: { fontSize: typography.size.display, fontWeight: typography.weight.bold, lineHeight: typography.size.display * 1.15 },
  title: { fontSize: typography.size.xxl, fontWeight: typography.weight.bold, lineHeight: typography.size.xxl * 1.2 },
  heading: { fontSize: typography.size.lg, fontWeight: typography.weight.bold, lineHeight: typography.size.lg * 1.3 },
  body: { fontSize: typography.size.md, lineHeight: typography.size.md * typography.lineHeight.normal },
  small: { fontSize: typography.size.sm, lineHeight: typography.size.sm * typography.lineHeight.normal },
  caption: { fontSize: typography.size.xs, lineHeight: typography.size.xs * typography.lineHeight.normal },
};

export function Text({ variant = 'body', muted, style, children, ...rest }: { variant?: Variant; muted?: boolean; style?: StyleProp<TextStyle>; children?: React.ReactNode } & Omit<React.ComponentProps<typeof RNText>, 'style'>) {
  const heading = variant === 'display' || variant === 'title' || variant === 'heading';
  const lang = useLang();
  return (
    <RNText accessibilityRole={heading ? 'header' : undefined} {...rest} {...(rest.accessibilityLabel ? { accessibilityLabel: t(rest.accessibilityLabel, lang) } : null)}
      style={[{ color: muted ? colors.inkMuted : colors.ink }, variants[variant], style]}>
      {translateNode(children, lang)}
    </RNText>
  );
}

// ---- focus visible (web) ------------------------------------------------------------------------------------------
const focusRing: ViewStyle = Platform.OS === 'web' ? ({ outlineStyle: 'solid', outlineWidth: 3, outlineColor: colors.focus, outlineOffset: 2 } as unknown as ViewStyle) : {};

// ---- bouton -----------------------------------------------------------------------------------------------------------------
export function Button({ label, onPress, variant = 'primary', loading, disabled, accessibilityLabel, style, testID, selected }:
  { label: string; onPress?: () => void; variant?: 'primary' | 'secondary' | 'danger' | 'ghost' | 'highlight'; loading?: boolean; disabled?: boolean; accessibilityLabel?: string; style?: StyleProp<ViewStyle>; testID?: string; /** Bouton-filtre : état « sélectionné » exposé en aria-pressed (lecteurs d'écran, tests). */ selected?: boolean } & Pick<PressableProps, 'onPress'>) {
  const [focused, setFocused] = React.useState(false);
  const [hovered, setHovered] = React.useState(false);
  const reduce = useReducedMotion();
  const lang = useLang();
  const inactive = disabled || loading;
  // Désactivé : couleurs dédiées (texte ≥ 4,5:1 sur son fond), pas une simple baisse d'opacité qui rendrait le libellé illisible.
  const solid = variant === 'primary' || variant === 'danger' || variant === 'highlight';
  const bg = disabled ? colors.disabledBg : variant === 'highlight' ? colors.highlight : variant === 'primary' ? (hovered ? colors.accentStrong : colors.accent) : variant === 'danger' ? '#7F1D1D' : variant === 'secondary' ? (hovered ? colors.accentSoft : colors.surface) : hovered ? colors.accentSoft : 'transparent';
  const fg = disabled ? colors.disabledFg : variant === 'highlight' ? lightColors.ink : variant === 'primary' || variant === 'danger' ? colors.onAccent : colors.accentStrong;
  const web = Platform.OS === 'web';
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={t(accessibilityLabel ?? label, lang)}
      // react-native-web 0.21 ignore accessibilityState : les états sont exposés par les attributs aria-*.
      aria-busy={!!loading}
      aria-disabled={!!inactive}
      aria-pressed={selected}
      disabled={inactive}
      onPress={onPress}
      onFocus={() => setFocused(isKeyboardFocus())}
      onBlur={() => setFocused(false)}
      {...(web ? ({ onHoverIn: () => setHovered(true), onHoverOut: () => setHovered(false) } as object) : {})}
      style={({ pressed }) => [styles.button, { backgroundColor: pressed && solid && !disabled ? colors.accentStrong : bg, borderColor: disabled ? colors.border : solid ? bg : variant === 'ghost' ? 'transparent' : hovered ? colors.accent : '#B8C7BD', opacity: loading ? 0.8 : 1 },
        pressed && !reduce ? { transform: [{ scale: 0.985 }] } : null,
        web ? ({ transitionProperty: 'transform, background-color, border-color', transitionDuration: reduce ? '0ms' : `${motion.control}ms`, cursor: inactive ? 'not-allowed' : 'pointer' } as unknown as ViewStyle) : null,
        focused && focusRing, style]}
    >
      {loading ? <ActivityIndicator color={fg} size="small" /> : null}
      <RNText style={{ color: fg, fontSize: typography.size.md, fontWeight: typography.weight.bold }}>{t(label, lang)}</RNText>
    </Pressable>
  );
}

// ---- carte, badge, champ ---------------------------------------------------------------------------------------------
export function Card({ children, style, onPress, accessibilityLabel, testID }: { children?: React.ReactNode; style?: StyleProp<ViewStyle>; onPress?: () => void; accessibilityLabel?: string; testID?: string }) {
  const [focused, setFocused] = React.useState(false);
  const [hovered, setHovered] = React.useState(false);
  if (!onPress) return <View testID={testID} style={[styles.card, style]}>{children}</View>;
  // Survol (web) : la carte se soulève ; appui : léger enfoncement. Transitions de 160 ms ; aucune information n'est portée par l'animation seule.
  const web = Platform.OS === 'web';
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityLabel={accessibilityLabel} onPress={onPress} onFocus={() => setFocused(isKeyboardFocus())} onBlur={() => setFocused(false)}
      {...(web ? ({ onHoverIn: () => setHovered(true), onHoverOut: () => setHovered(false) } as object) : {})}
      style={({ pressed }) => [styles.card, web && ({ transitionProperty: 'transform, box-shadow, border-color', transitionDuration: `${motion.control}ms`, cursor: 'pointer' } as unknown as ViewStyle),
        hovered && { transform: [{ translateY: -2 }], borderColor: colors.accent, shadowOpacity: 0.14, shadowRadius: 14 }, pressed && { opacity: 0.92, transform: [{ scale: 0.996 }] }, focused && focusRing, style]}>
      {children}
    </Pressable>
  );
}

/** Le sens n'est jamais porté par la couleur seule : le libellé texte est toujours présent. */
export function Badge({ label, tone = 'neutral', testID }: { label: string; tone?: StatusTone; testID?: string }) {
  const c = statusColors[tone];
  const lang = useLang();
  return (
    <View testID={testID} style={[styles.badge, { backgroundColor: c.bg }]} accessible accessibilityLabel={t(`Statut : ${t(label, lang)}`, lang)}>
      <RNText style={{ color: c.fg, fontSize: typography.size.xs, fontWeight: typography.weight.bold }}>{t(label, lang)}</RNText>
    </View>
  );
}

export function OrderStatusBadge({ status }: { status: string }) {
  const s = orderStatus[status] ?? { label: status, tone: 'neutral' as StatusTone };
  return <Badge label={s.label} tone={s.tone} testID={`order-status-${status}`} />;
}

export function RepairStatusBadge({ status }: { status: string }) {
  const s = repairStatus[status] ?? { label: status, tone: 'neutral' as StatusTone };
  return <Badge label={s.label} tone={s.tone} testID={`repair-status-${status}`} />;
}

export function UnitStatusBadge({ status }: { status: string }) {
  const s = unitStatus[status] ?? { label: status, tone: 'neutral' as StatusTone };
  return <Badge label={s.label} tone={s.tone} testID={`unit-status-${status}`} />;
}

export interface ProposalView {
  id: string; rank: number; product_name: string; product_sku?: string; unit_serial: string; grade: string; price_cents: number;
  match_type: string; score: number; status: string; explanation: { summary: string; criteria: { code: string; label: string; points: number }[]; warnings?: string[] };
  warehouse_id?: number;
}

/** Police des titres de cartes (serif système : aucune police embarquée). */
export const serifFamily = Platform.select({ web: 'Georgia, "Times New Roman", serif', ios: 'Georgia', default: 'serif' });

const GRADE_TEXT: Record<string, string> = { A: 'Grade A', B: 'Grade B', C: 'Grade C' };

/**
 * Une proposition de pièce : compatibilité vérifiée, prix, état de l'exemplaire et action de réservation en évidence ; les raisons du score (critères, points, avertissements)
 * sont rangées dans le volet « Pourquoi cette pièce ? » (fermé par défaut, ouvert au clavier ou au toucher). La réservation n'a lieu qu'à l'acceptation explicite : le bouton se
 * verrouille pendant la requête (`busy`) et la page parente ajoute un verrou contre le double envoi.
 */
export function ProposalCard({ p, canDecide, busy, onAccept, onReject }: { p: ProposalView; canDecide: boolean; busy?: boolean; onAccept?: () => void; onReject?: () => void }) {
  const reduce = useReducedMotion();
  const [why, setWhy] = React.useState(false);
  const [focused, setFocused] = React.useState(false);
  const open = p.status === 'PROPOSED';
  const exact = p.match_type === 'EXACT';
  const tone: StatusTone = p.status === 'ACCEPTED' ? 'success' : p.status === 'PROPOSED' ? 'info' : 'neutral';
  const statusLabel = ({ PROPOSED: 'Proposition ouverte', ACCEPTED: 'Acceptée — pièce réservée', REJECTED: 'Refusée', UNAVAILABLE: 'Plus disponible', SUPERSEDED: 'Remplacée' } as Record<string, string>)[p.status] ?? p.status;
  const compat = exact ? statusColors.success : statusColors.warning;
  const web = Platform.OS === 'web';
  return (
    <Card testID={`proposal-${p.rank}`} style={{ gap: spacing.md, borderWidth: p.status === 'ACCEPTED' ? 2 : borders.thin, borderColor: p.status === 'ACCEPTED' ? colors.accent : colors.border }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: spacing.md, flexWrap: 'wrap' }}>
        <View style={{ flexShrink: 1, gap: 2 }}>
          <Text style={{ fontFamily: serifFamily, fontWeight: typography.weight.bold, fontSize: typography.size.xl, lineHeight: 28 }} accessibilityRole="header" testID={`proposal-name-${p.rank}`}>{p.product_name}</Text>
          <Text variant="caption" muted>Exemplaire n° {p.unit_serial}{p.product_sku ? ` · réf. ${p.product_sku}` : ''}</Text>
        </View>
        <Text testID={`proposal-price-${p.rank}`} style={{ fontFamily: serifFamily, fontWeight: typography.weight.bold, fontSize: typography.size.xxl, color: colors.accentStrong, fontVariant: ['tabular-nums'] }}>{formatMoney(p.price_cents)}</Text>
      </View>
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
        <View testID={`proposal-compat-${p.rank}`} accessible accessibilityLabel={t(exact ? 'Compatibilité vérifiée' : 'Compatibilité documentée, non validée')}
          style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.xs + 2, backgroundColor: compat.bg, borderRadius: radii.pill, paddingHorizontal: spacing.md, paddingVertical: spacing.xs + 2 }}>
          <Ionicons name={exact ? 'shield-checkmark' : 'alert-circle-outline'} size={16} color={compat.fg} />
          <RNText style={{ color: compat.fg, fontWeight: typography.weight.bold, fontSize: typography.size.sm }}>{t(exact ? 'Compatibilité vérifiée' : 'Compatibilité documentée, non validée')}</RNText>
        </View>
        <Badge label={`Exemplaire contrôlé · ${GRADE_TEXT[p.grade] ?? `Grade ${p.grade}`}`} tone="neutral" testID={`proposal-grade-${p.rank}`} />
        <Badge label={`Score ${p.score}/100`} tone="info" testID={`proposal-score-${p.rank}`} />
        <Badge label={statusLabel} tone={tone} testID={`proposal-status-${p.rank}`} />
      </View>

      <Pressable testID={`proposal-why-${p.rank}`} accessibilityRole="button" accessibilityLabel={t('Pourquoi cette pièce ?')} aria-expanded={why} onPress={() => setWhy((w) => !w)}
        onFocus={() => setFocused(isKeyboardFocus())} onBlur={() => setFocused(false)}
        style={[{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: layout.touchTarget, alignSelf: 'flex-start' }, focused && focusRing]}>
        <Ionicons name={why ? 'chevron-up' : 'chevron-down'} size={18} color={colors.accentStrong} />
        <RNText style={{ color: colors.accentStrong, fontWeight: typography.weight.bold, fontSize: typography.size.md }}>{t('Pourquoi cette pièce ?')}</RNText>
      </Pressable>
      {why ? (
        <Animated.View entering={reduce ? undefined : FadeIn.duration(motion.panel)} testID={`proposal-explanation-${p.rank}`} style={{ gap: 2, backgroundColor: colors.bg, borderRadius: radii.md, borderWidth: 1, borderColor: colors.border, padding: spacing.md }}>
          <Text variant="small" style={{ fontWeight: typography.weight.medium }}>{p.explanation.summary}</Text>
          {p.explanation.criteria.map((c) => (
            <Text key={c.code} variant="caption" muted>{`+${c.points} · ${c.label}`}</Text>
          ))}
          {p.explanation.warnings?.map((w) => <Text key={w} variant="caption" style={{ color: statusColors.warning.fg }}>{w}</Text>)}
        </Animated.View>
      ) : null}

      {open && canDecide ? (
        <View style={{ gap: spacing.xs }}>
          <View style={{ flexDirection: 'row', gap: spacing.md, flexWrap: 'wrap' }}>
            <Button testID={`accept-${p.rank}`} label="Accepter et réserver cette pièce" loading={busy} onPress={onAccept} />
            <Button testID={`reject-${p.rank}`} label="Refuser" variant="secondary" onPress={onReject} />
          </View>
          <Text variant="caption" muted>La pièce n'est réservée qu'après votre accord ; refuser ne coûte rien.</Text>
        </View>
      ) : null}
    </Card>
  );
}

export function TextField({ label, error, style, ...rest }: { label: string; error?: string; style?: StyleProp<ViewStyle> } & TextInputProps) {
  const [focused, setFocused] = React.useState(false);
  const lang = useLang();
  return (
    <View style={[{ gap: spacing.xs }, style]}>
      <Text variant="small" style={{ fontWeight: typography.weight.medium }}>{label}</Text>
      <TextInput accessibilityLabel={t(label, lang)} placeholderTextColor={colors.inkMuted} {...rest} {...(rest.placeholder ? { placeholder: t(rest.placeholder, lang) } : null)} onFocus={(e) => { setFocused(true); rest.onFocus?.(e); }} onBlur={(e) => { setFocused(false); rest.onBlur?.(e); }}
        style={[styles.input, focused && { borderColor: colors.focus, borderWidth: 2 }, !!error && { borderColor: '#7F1D1D' }]} />
      {error ? <Text variant="caption" style={{ color: '#7F1D1D' }} accessibilityLiveRegion="polite">{error}</Text> : null}
    </View>
  );
}

// ---- états : chargement, vide, erreur ------------------------------------------------------------------------------------
export function Skeleton({ width, height = 16, style }: { width?: number | `${number}%`; height?: number; style?: StyleProp<ViewStyle> }) {
  const reduce = useReducedMotion();
  const o = useSharedValue(1);
  useEffect(() => {
    if (!reduce) o.value = withRepeat(withSequence(withTiming(0.5, { duration: motion.slow * 2 }), withTiming(1, { duration: motion.slow * 2 })), -1);
  }, [reduce, o]);
  const a = useAnimatedStyle(() => ({ opacity: o.value }));
  return <Animated.View accessibilityElementsHidden importantForAccessibility="no" style={[{ width: width ?? '100%', height, borderRadius: radii.sm, backgroundColor: colors.surfaceAlt }, a, style]} />;
}

export function LoadingList({ rows = 4, testID }: { rows?: number; testID?: string }) {
  return (
    <View testID={testID} accessibilityLabel={t('Chargement en cours')} accessibilityRole="progressbar" style={{ gap: spacing.md }}>
      {Array.from({ length: rows }, (_, i) => <Card key={i}><Skeleton width="60%" height={18} /><Skeleton height={12} style={{ marginTop: spacing.sm }} /><Skeleton width="40%" height={12} style={{ marginTop: spacing.xs }} /></Card>)}
    </View>
  );
}

export function EmptyState({ title, hint, action, testID }: { title: string; hint?: string; action?: React.ReactNode; testID?: string }) {
  return (
    <View testID={testID} style={styles.centerBox}>
      <Text variant="heading">{title}</Text>
      {hint ? <Text muted style={{ textAlign: 'center' }}>{hint}</Text> : null}
      {action}
    </View>
  );
}

/** Erreur toujours visible, avec une nouvelle tentative EXPLICITE ; l'identifiant de corrélation aide le support. */
export function ErrorState({ message, correlationId, onRetry, testID }: { message: string; correlationId?: string; onRetry?: () => void; testID?: string }) {
  return (
    <View testID={testID} accessibilityRole="alert" accessibilityLiveRegion="assertive" style={[styles.centerBox, { backgroundColor: statusColors.danger.bg, borderRadius: radii.md }]}>
      <Text variant="heading" style={{ color: statusColors.danger.fg }}>Une erreur est survenue</Text>
      <Text style={{ color: statusColors.danger.fg, textAlign: 'center' }}>{message}</Text>
      {correlationId ? <Text variant="caption" style={{ color: statusColors.danger.fg }}>Référence : {correlationId}</Text> : null}
      {onRetry ? <Button label="Réessayer" variant="secondary" onPress={onRetry} /> : null}
    </View>
  );
}

/** Écran indisponible : la fonctionnalité n'a pas (encore) de traitement derrière ; on ne montre JAMAIS de chiffres inventés. */
export function Unavailable({ what, why, testID }: { what: string; why: string; testID?: string }) {
  return (
    <View testID={testID} style={[styles.centerBox, { backgroundColor: statusColors.neutral.bg, borderRadius: radii.md }]} accessibilityRole="summary">
      <Badge label="Indisponible" tone="neutral" />
      <Text variant="heading">{what}</Text>
      <Text muted style={{ textAlign: 'center' }}>{why}</Text>
    </View>
  );
}

/** Message qui apparaît en fondu (supprimé si l'utilisateur réduit les animations) — ne bloque jamais l'action. */
export function Notice({ tone, children, testID }: { tone: StatusTone; children: React.ReactNode; testID?: string }) {
  const reduce = useReducedMotion();
  const o = useSharedValue(reduce ? 1 : 0);
  useEffect(() => { o.value = withTiming(1, { duration: reduce ? motion.reduced : motion.normal }); }, [o, reduce]);
  const a = useAnimatedStyle(() => ({ opacity: o.value, transform: [{ translateY: (1 - o.value) * 6 }] }));
  const c = statusColors[tone];
  return (
    <Animated.View testID={testID} accessibilityRole="alert" accessibilityLiveRegion="polite" style={[{ backgroundColor: c.bg, borderRadius: radii.md, padding: spacing.md }, a]}>
      {typeof children === 'string' ? <Text style={{ color: c.fg }}>{children}</Text> : children}
    </Animated.View>
  );
}

/** Place à réserver en bas du contenu qui DÉFILE pour un élément flottant de l'application (ex. bouton « Assistant ») : jamais de contenu masqué ni de clic intercepté. */
export const FloatingReserveContext = React.createContext(0);

/** Pied de page de l'application, placé à la fin du contenu des écrans qui défilent (`Screen scroll`). `null` : aucun (back-office). */
export const FooterContext = React.createContext<React.ReactNode>(null);

/**
 * Contenu centré à largeur maximale, adapté mobile → tablette → bureau. `scroll` : la page défile (ScrollView) ; `bottomSpace` réserve de la place
 * en bas du défilement (barre d'achat fixe) pour qu'aucun contenu ne soit masqué.
 */
export function Screen({ children, style, testID, scroll, bottomSpace = 0 }: { children?: React.ReactNode; style?: StyleProp<ViewStyle>; testID?: string; scroll?: boolean; bottomSpace?: number }) {
  const floating = React.useContext(FloatingReserveContext);
  const footer = React.useContext(FooterContext);
  const inner = (
    <View style={[{ flex: scroll ? undefined : 1, flexGrow: scroll ? 1 : undefined, width: '100%', maxWidth: layout.contentMaxWidth, alignSelf: 'center', padding: spacing.lg, paddingBottom: spacing.lg + bottomSpace + (scroll ? floating : 0), gap: spacing.lg }, style]}>{children}</View>
  );
  return (
    <View testID={testID} style={{ flex: 1, backgroundColor: colors.bg }}>
      {scroll ? <ScrollView style={{ flex: 1 }} contentContainerStyle={{ flexGrow: 1 }} keyboardShouldPersistTaps="handled">{inner}{footer}</ScrollView> : inner}
    </View>
  );
}

const styles = StyleSheet.create({
  button: { minHeight: layout.touchTarget, paddingHorizontal: spacing.lg, borderRadius: radii.md, borderWidth: borders.thin, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: spacing.sm },
  card: { backgroundColor: colors.surface, borderRadius: radii.lg, padding: spacing.lg, borderWidth: borders.thin, borderColor: colors.border, ...shadows.card },
  badge: { alignSelf: 'flex-start', paddingHorizontal: spacing.sm, paddingVertical: spacing.xs, borderRadius: radii.pill },
  input: { minHeight: layout.touchTarget, borderWidth: borders.thin, borderColor: colors.inputBorder, borderRadius: radii.md, paddingHorizontal: spacing.md, backgroundColor: colors.surface, color: colors.ink, fontSize: typography.size.md },
  centerBox: { alignItems: 'center', justifyContent: 'center', gap: spacing.md, padding: spacing.xl },
});

export { Animated };

// ---- graphiques et illustrations (react-native-svg) ----
export * from './charts';
export * from './art';
export * from './shell';
export * from './theme';
export * from './signin';
export * from './dialog';
export * from './timeline';
export * from './filters';
export * from './photo';
export * from './photo-shared';
export * from './effects';
export * from './i18n';
export * from './unsaved';
export * from './map';
export * from './assistant-history';
