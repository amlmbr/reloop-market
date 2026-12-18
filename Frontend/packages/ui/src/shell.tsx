/**
 * Coque responsive partagée par le front-office et le back-office (refonte jade, d'après la maquette). UNE configuration de navigation (`NavItem[]`) alimente la barre
 * latérale (bureau), le rail (tablette), la barre inférieure (téléphone) et le tiroir : aucune liste de routes parallèle.
 * Le mode est choisi d'après la LARGEUR disponible (pas le type d'appareil) : un navigateur redimensionné adopte le mode compact.
 *   téléphone  < 768  : barre du haut + barre inférieure fixe (≤ 5 destinations) + tiroir (burger) pour le reste
 *   tablette   768–1023 : rail d'icônes + barre du haut + tiroir (burger)
 *   bureau     ≥ 1024 : barre latérale jade foncé persistante (réductible en rail) + barre du haut ; jamais de barre inférieure
 * Barre latérale : groupes de navigation, ligne active menthe dont l'indicateur GLISSE d'une rubrique à l'autre, réduction en rail animée, libellés en infobulle au survol
 * et au focus quand elle est réduite. Les durées viennent de `motion` (contrôles 120–160 ms, panneaux 180–260 ms) et tombent à 0 si l'utilisateur réduit les animations.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { BackHandler, Platform, Pressable, ScrollView, TextInput, View, useWindowDimensions, type ViewStyle } from 'react-native';
import Animated, { Easing, FadeIn, useAnimatedStyle, useReducedMotion, useSharedValue, withSequence, withTiming } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { borders, breakpointFor, colors, iconSizes, layout, motion, radii, shadows, shell, spacing, typography, zIndex, type Breakpoint } from '@reloop/design-tokens';
import { Text } from './index';
import { isKeyboardFocus } from './focus';
import { ThemeToggle } from './theme';
import { LanguageSwitch, t, useLang, type Lang } from './i18n';

type ViewNode = React.ComponentRef<typeof View>;
export type IconName = keyof typeof Ionicons.glyphMap;

export interface NavItem {
  id: string;
  href: string;
  label: string;
  /** Libellé court pour la barre inférieure (le nom accessible reste `label`). */
  shortLabel?: string;
  icon: IconName;
  testID?: string;
  /** Présent dans la barre inférieure du téléphone (5 au maximum). */
  bottom?: boolean;
  /** Rubrique secondaire : rangée dans le tiroir (téléphone / tablette). */
  secondary?: boolean;
  /** Groupe de navigation (titre au-dessus des rubriques dans la barre latérale ; première partie du fil d'Ariane). */
  group?: string;
  /** Nombre réel (panier…) ; `undefined` ou 0 = aucun badge. */
  badge?: number;
  /** Mention honnête pour une rubrique non développée (affichée en texte, ex. « Non disponible »). */
  note?: string;
}

export interface ShellUser { name: string; detail?: string }

export interface ShellProps {
  brand: { name: string; tagline?: string };
  items: NavItem[];
  pathname: string;
  title: string;
  /** Page enfant (fiche, suivi…) : le bouton retour remplace le burger sur téléphone/tablette. */
  showBack?: boolean;
  onBack?: () => void;
  onNavigate: (href: string) => void;
  user?: ShellUser | null;
  onSignIn?: () => void;
  onSignOut?: () => void;
  signInTestID?: string;
  signOutTestID?: string;
  userTestID?: string;
  /** Recherche globale : le texte soumis est transmis à l'application (ex. ouvrir le catalogue filtré). */
  search?: { placeholder: string; onSubmit: (text: string) => void; testID?: string };
  /** Cloche d'alertes : uniquement si l'application a de vraies alertes à montrer. */
  alerts?: { count: number; label: string; onPress: () => void; testID?: string };
  testIDPrefix?: string;
  /** Choix de langue (l'application l'enregistre sur le compte quand l'utilisateur est connecté). */
  onLanguageChange?: (lang: Lang) => void;
  children: React.ReactNode;
}

const isDom = Platform.OS === 'web';
const ringOn: ViewStyle = isDom ? ({ outlineStyle: 'solid', outlineWidth: 3, outlineColor: colors.focus, outlineOffset: 2 } as unknown as ViewStyle) : {};
const ringDark: ViewStyle = isDom ? ({ outlineStyle: 'solid', outlineWidth: 3, outlineColor: shell.focus, outlineOffset: 2 } as unknown as ViewStyle) : {};
const bez = (c: number[]) => Easing.bezier(c[0], c[1], c[2], c[3]);
const css = (o: Record<string, string | number>) => (isDom ? (o as unknown as ViewStyle) : null);

export function useBreakpoint(): Breakpoint {
  const { width } = useWindowDimensions();
  return breakpointFor(width);
}

export function isRouteActive(href: string, pathname: string): boolean {
  return href === '/' ? pathname === '/' : pathname === href || pathname.startsWith(`${href}/`);
}

const initials = (name: string) => (name.trim().split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((s) => s[0]!.toUpperCase()).join('') || '?');

// ---- éléments communs -----------------------------------------------------------------------------------------------------
/** Pastille de nombre réel ; un petit rebond (réduit/supprimé si l'utilisateur réduit les animations) signale une MISE À JOUR déjà effective. */
export function CountBadge({ value, testID, tone = 'dark' }: { value?: number; testID?: string; tone?: 'dark' | 'light' }) {
  const reduce = useReducedMotion();
  const s = useSharedValue(1);
  const prev = useRef(value ?? 0);
  useEffect(() => {
    if ((value ?? 0) > prev.current && !reduce) s.value = withSequence(withTiming(1.25, { duration: motion.control / 2 }), withTiming(1, { duration: motion.control }));
    prev.current = value ?? 0;
  }, [value, reduce, s]);
  const a = useAnimatedStyle(() => ({ transform: [{ scale: s.value }] }));
  if (!value) return null;
  return (
    <Animated.View testID={testID} accessible={false} style={[{ minWidth: 20, height: 20, paddingHorizontal: 5, borderRadius: 10, backgroundColor: tone === 'light' ? shell.active : colors.accent, alignItems: 'center', justifyContent: 'center' }, a]}>
      <Text variant="caption" style={{ color: tone === 'light' ? shell.onActive : '#FFFFFF', fontWeight: '700', fontSize: 11, lineHeight: 14, fontVariant: ['tabular-nums'] }}>{value > 99 ? '99+' : value}</Text>
    </Animated.View>
  );
}

/** Marque : pastille jade avec la flèche de réemploi ; `tone="dark"` pour la barre latérale jade foncé. */
export function BrandMark({ name, tagline, compact, tone = 'light' }: { name: string; tagline?: string; compact?: boolean; tone?: 'light' | 'dark' }) {
  const dark = tone === 'dark';
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md }} accessibilityRole="image" accessibilityLabel={tagline ? `${name}, ${tagline}` : name}>
      <View style={{ width: 38, height: 38, borderRadius: 19, borderWidth: 2, borderColor: dark ? shell.active : colors.accent, alignItems: 'center', justifyContent: 'center' }}>
        <Ionicons name="sync" size={iconSizes.md} color={dark ? shell.active : colors.accent} />
      </View>
      {compact ? null : (
        <View style={{ flexShrink: 1 }}>
          <Text variant="heading" style={{ fontWeight: typography.weight.bold, color: dark ? shell.text : colors.ink }} numberOfLines={1}>{name}</Text>
          {tagline ? <Text variant="caption" style={{ color: dark ? shell.muted : colors.inkMuted }} numberOfLines={1}>{tagline}</Text> : null}
        </View>
      )}
    </View>
  );
}

type NavMode = 'sidebar' | 'rail' | 'bottom' | 'drawer';

function NavButton({ item, active, mode, onPress, prefix, onTip, paintActive }: { item: NavItem; active: boolean; mode: NavMode; onPress: () => void; prefix?: string; onTip?: (label: string | null, el?: unknown) => void; paintActive?: boolean }) {
  const reduce = useReducedMotion();
  const [focused, setFocused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const ref = useRef<ViewNode>(null);
  const dark = mode !== 'bottom';
  const bottom = mode === 'bottom';
  const rail = mode === 'rail';
  const label = bottom ? (item.shortLabel ?? item.label) : item.label;
  const color = dark ? (active ? shell.onActive : shell.text) : (active ? colors.accentStrong : colors.ink);
  const hover = isDom ? ({ onHoverIn: () => { setHovered(true); if (rail) onTip?.(item.label, ref.current); }, onHoverOut: () => { setHovered(false); if (rail) onTip?.(null); } } as object) : {};
  const activeBg = bottom ? colors.accentSoft : shell.active;
  return (
    <Pressable
      ref={ref}
      testID={item.testID ? `${prefix ?? ''}${item.testID}` : undefined}
      accessibilityRole={isDom ? 'link' : 'button'}
      accessibilityLabel={item.badge ? `${item.label}, ${item.badge}` : item.label}
      aria-current={active ? 'page' : undefined}
      onPress={onPress}
      onFocus={() => { setFocused(isKeyboardFocus()); if (rail) onTip?.(item.label, ref.current); }}
      onBlur={() => { setFocused(false); if (rail) onTip?.(null); }}
      {...hover}
      // Entrée active le lien au clavier (react-native-web ne le fait pas pour le rôle « link »).
      {...(isDom ? ({ onKeyDown: (e: { key: string }) => { if (e.key === 'Enter') onPress(); } } as object) : {})}
      style={({ pressed }) => [
        {
          minHeight: layout.touchTarget, borderRadius: radii.md, flexDirection: bottom || rail ? 'column' : 'row', alignItems: 'center', justifyContent: bottom || rail ? 'center' : 'flex-start',
          gap: bottom || rail ? 2 : spacing.md, paddingHorizontal: bottom ? 0 : rail ? 0 : spacing.md, paddingVertical: bottom ? 6 : spacing.sm,
          backgroundColor: active && (paintActive || bottom) ? activeBg : hovered && !active ? (dark ? shell.hover : colors.surfaceAlt) : 'transparent',
          opacity: pressed ? 0.9 : 1, transform: [{ scale: pressed && !reduce ? 0.98 : 1 }],
        },
        bottom ? { flex: 1 } : null, rail ? { width: 52, alignSelf: 'center' } : null,
        css({ transitionProperty: 'background-color, transform', transitionDuration: reduce ? '0ms' : `${motion.control}ms`, cursor: 'pointer' }),
        focused ? (dark ? ringDark : ringOn) : null,
      ]}
    >
      <View>
        <Ionicons name={item.icon} size={bottom ? iconSizes.lg : iconSizes.md + 2} color={color} />
        {(bottom || rail) && item.badge ? <View style={{ position: 'absolute', top: -6, right: -10 }}><CountBadge value={item.badge} tone={dark ? 'light' : 'dark'} /></View> : null}
      </View>
      {rail ? null : (
        <View style={{ flexShrink: 1 }}>
          <Text numberOfLines={1} style={{ color, fontWeight: active ? '700' : '500', fontSize: bottom ? 10.5 : typography.size.md }}>{label}</Text>
          {!bottom && item.note ? <Text variant="caption" style={{ color: dark ? shell.muted : colors.inkMuted }}>{item.note}</Text> : null}
        </View>
      )}
      {!bottom && !rail && item.badge ? <View style={{ marginLeft: 'auto' }}><CountBadge value={item.badge} tone="light" testID={item.testID ? `${prefix ?? ''}${item.testID}-badge` : undefined} /></View> : null}
    </Pressable>
  );
}

// ---- profil (bas de la barre latérale / du tiroir) ---------------------------------------------------------------------------
function ProfileBlock({ user, onSignIn, onSignOut, signInTestID, signOutTestID, userTestID, compact }: Pick<ShellProps, 'user' | 'onSignIn' | 'onSignOut' | 'signInTestID' | 'signOutTestID' | 'userTestID'> & { compact?: boolean }) {
  if (!user) {
    return onSignIn ? (
      <Pressable testID={signInTestID} accessibilityRole="button" accessibilityLabel={t('Se connecter')} onPress={onSignIn} style={{ minHeight: layout.touchTarget, borderRadius: radii.md, backgroundColor: shell.active, alignItems: 'center', justifyContent: 'center', flexDirection: 'row', gap: spacing.sm, paddingHorizontal: compact ? 0 : spacing.md, width: compact ? 52 : undefined, alignSelf: compact ? 'center' : undefined }}>
        <Ionicons name="log-in-outline" size={iconSizes.md} color={shell.onActive} />
        {compact ? null : <Text style={{ color: shell.onActive, fontWeight: '700' }}>Se connecter</Text>}
      </Pressable>
    ) : null;
  }
  return (
    <View style={{ gap: spacing.sm, borderTopWidth: borders.thin, borderColor: shell.line, paddingTop: spacing.md }}>
      {compact ? null : (
        <View style={{ gap: 2, paddingHorizontal: spacing.xs }}>
          <Text variant="small" style={{ fontWeight: '700', color: shell.text }} testID={userTestID} numberOfLines={1}>{user.name}</Text>
          {user.detail ? <Text variant="caption" style={{ color: shell.muted }} numberOfLines={2}>{user.detail}</Text> : null}
        </View>
      )}
      {onSignOut ? (
        <Pressable testID={signOutTestID} accessibilityRole="button" accessibilityLabel={t('Se déconnecter')} onPress={onSignOut}
          style={({ pressed }) => ({ minHeight: layout.touchTarget, borderRadius: radii.md, borderWidth: borders.thin, borderColor: shell.line, alignItems: 'center', justifyContent: 'center', flexDirection: 'row', gap: spacing.sm, opacity: pressed ? 0.85 : 1, width: compact ? 52 : undefined, alignSelf: compact ? 'center' : undefined })}>
          <Ionicons name="log-out-outline" size={iconSizes.md} color={shell.text} />
          {compact ? null : <Text style={{ fontWeight: '600', color: shell.text }}>Se déconnecter</Text>}
        </Pressable>
      ) : null}
    </View>
  );
}

// ---- barre latérale (bureau) et rail (tablette) ---------------------------------------------------------------------------
type Row = { kind: 'group'; key: string; label: string } | { kind: 'item'; key: string; item: NavItem };

function buildRows(items: NavItem[]): Row[] {
  const rows: Row[] = [];
  let last: string | undefined;
  for (const i of items) {
    const g = i.group ?? (i.secondary ? 'Autres rubriques' : undefined);
    if (g && g !== last) rows.push({ kind: 'group', key: `g-${g}`, label: g });
    if (g) last = g;
    rows.push({ kind: 'item', key: i.id, item: i });
  }
  return rows;
}

/**
 * Barre latérale jade foncé. Un SEUL indicateur menthe est positionné derrière la rubrique active ; il glisse (180–260 ms) quand la route change ou que la barre
 * se réduit. Réduite (rail), chaque rubrique garde son nom accessible et affiche une infobulle au survol et au focus clavier.
 */
function Sidebar({ p, collapsed, setCollapsed, forced }: { p: ShellProps; collapsed: boolean; setCollapsed?: (v: boolean) => void; forced?: boolean }) {
  const reduce = useReducedMotion();
  const rows = buildRows(p.items);
  const w = collapsed ? layout.sidebarRailWidth : layout.sidebarWidth;
  const rootRef = useRef<ViewNode>(null);
  const [fw, setFw] = useState(false);
  const [tip, setTip] = useState<{ label: string; top: number } | null>(null);
  const [pos, setPos] = useState<Record<string, { y: number; h: number }>>({});
  const activeId = p.items.find((i) => isRouteActive(i.href, p.pathname))?.id;
  const y = useSharedValue(0);
  const h = useSharedValue(0);
  const o = useSharedValue(0);
  const seen = useRef(false);

  useEffect(() => {
    const a = activeId ? pos[activeId] : undefined;
    if (!a) { o.value = 0; return; }
    const d = reduce ? 0 : motion.panel;
    if (!seen.current) { y.value = a.y; h.value = a.h; seen.current = true; }
    else { y.value = withTiming(a.y, { duration: d, easing: bez(motion.easing.emphasized) }); h.value = withTiming(a.h, { duration: d, easing: bez(motion.easing.emphasized) }); }
    o.value = withTiming(1, { duration: d });
  }, [activeId, pos, reduce, y, h, o]);
  const indicator = useAnimatedStyle(() => ({ top: y.value, height: h.value, opacity: o.value }));

  const onTip = useCallback((label: string | null, el?: unknown) => {
    if (!label) { setTip(null); return; }
    const r = (el as HTMLElement | null)?.getBoundingClientRect?.();
    const root = (rootRef.current as unknown as HTMLElement | null)?.getBoundingClientRect?.();
    if (r && root) setTip({ label, top: r.top - root.top + r.height / 2 });
  }, []);

  return (
    <View ref={rootRef} role="navigation" accessibilityLabel={t('Navigation principale')} testID="sidebar"
      style={[{ width: w, backgroundColor: shell.sidebar, paddingVertical: spacing.lg, paddingHorizontal: spacing.md, gap: spacing.md, zIndex: zIndex.bar }, css({ transitionProperty: 'width', transitionDuration: reduce ? '0ms' : `${motion.panel}ms`, transitionTimingFunction: 'cubic-bezier(0.3,0,0,1)' })]}>
      <View style={{ minHeight: 44, justifyContent: 'center', alignItems: collapsed ? 'center' : 'flex-start', paddingHorizontal: collapsed ? 0 : spacing.xs }}>
        <BrandMark name={p.brand.name} tagline={p.brand.tagline} compact={collapsed} tone="dark" />
      </View>
      <View style={{ height: 1, backgroundColor: shell.line }} />
      <ScrollView contentContainerStyle={{ gap: spacing.xs }} style={{ flex: 1 }} showsVerticalScrollIndicator={false}>
        <View style={{ gap: spacing.xs, position: 'relative' }}>
          <Animated.View pointerEvents="none" accessibilityElementsHidden importantForAccessibility="no" testID="sidebar-indicator" style={[{ position: 'absolute', left: 0, right: 0, borderRadius: radii.md, backgroundColor: shell.active }, indicator]} />
          {rows.map((r) => r.kind === 'group' ? (
            collapsed
              ? <View key={r.key} style={{ height: 1, backgroundColor: shell.line, marginVertical: spacing.sm }} />
              : <Text key={r.key} variant="caption" accessibilityRole="header" style={{ color: shell.muted, textTransform: 'uppercase', letterSpacing: 0.8, paddingHorizontal: spacing.md, paddingTop: spacing.md, paddingBottom: spacing.xs }}>{r.label}</Text>
          ) : (
            <View key={r.key} onLayout={(e) => { const { y: ly, height } = e.nativeEvent.layout; setPos((s) => (s[r.key]?.y === ly && s[r.key]?.h === height ? s : { ...s, [r.key]: { y: ly, h: height } })); }}>
              <NavButton item={r.item} mode={collapsed ? 'rail' : 'sidebar'} active={isRouteActive(r.item.href, p.pathname)} onPress={() => p.onNavigate(r.item.href)} onTip={onTip} />
            </View>
          ))}
        </View>
      </ScrollView>
      {forced ? null : (
        <Pressable testID="sidebar-toggle" accessibilityRole="button" accessibilityLabel={t(collapsed ? 'Déplier le menu latéral' : 'Réduire le menu latéral')} aria-expanded={!collapsed}
          onPress={() => setCollapsed?.(!collapsed)} onFocus={() => setFw(isKeyboardFocus())} onBlur={() => setFw(false)}
          style={[{ minHeight: layout.touchTarget, borderRadius: radii.md, flexDirection: 'row', alignItems: 'center', justifyContent: collapsed ? 'center' : 'flex-start', gap: spacing.md, paddingHorizontal: collapsed ? 0 : spacing.md }, fw ? ringDark : null]}>
          <Ionicons name={collapsed ? 'chevron-forward' : 'chevron-back'} size={iconSizes.md} color={shell.muted} />
          {collapsed ? null : <Text variant="small" style={{ color: shell.muted }}>Réduire le menu</Text>}
        </Pressable>
      )}
      <ProfileBlock {...p} compact={collapsed} />
      {tip && collapsed ? (
        <Animated.View key={tip.label} entering={reduce ? undefined : FadeIn.duration(motion.control)} pointerEvents="none" testID="sidebar-tooltip" accessibilityElementsHidden importantForAccessibility="no"
          {...(isDom ? ({ role: 'tooltip' } as object) : {})}
          style={{ position: 'absolute', left: w + 6, top: tip.top - 17, height: 34, justifyContent: 'center', paddingHorizontal: spacing.md, borderRadius: radii.sm, backgroundColor: shell.sidebarDeep, zIndex: zIndex.toast, ...shadows.raised }}>
          <Text variant="small" numberOfLines={1} style={{ color: shell.text, fontWeight: '600' }}>{tip.label}</Text>
        </Animated.View>
      ) : null}
    </View>
  );
}

// ---- barre inférieure (téléphone) ------------------------------------------------------------------------------------------
function MobileBottomBar({ p }: { p: ShellProps }) {
  const insets = useSafeAreaInsets();
  const items = p.items.filter((i) => i.bottom).slice(0, 5);
  return (
    <View role="navigation" aria-label={t('Navigation principale')} testID="bottom-bar"
      style={{ flexDirection: 'row', backgroundColor: shell.topbar, borderTopWidth: borders.thin, borderColor: colors.border, paddingHorizontal: spacing.xs, paddingTop: spacing.xs, paddingBottom: Math.max(insets.bottom, spacing.xs), zIndex: zIndex.bar }}>
      {items.map((i) => <NavButton key={i.id} item={i} mode="bottom" active={isRouteActive(i.href, p.pathname)} onPress={() => p.onNavigate(i.href)} />)}
    </View>
  );
}

// ---- menu du compte ----------------------------------------------------------------------------------------------------------
/**
 * Menu du compte : bouton rond (initiales) qui ouvre un petit menu (nom, rôles, déconnexion). Échap ou un clic à l'extérieur le ferme ; le focus entre dans le menu à l'ouverture
 * et revient au bouton à la fermeture. Le serveur reste l'autorité : le menu n'ajoute aucun droit.
 */
function AccountMenu({ p }: { p: ShellProps }) {
  const reduce = useReducedMotion();
  const [open, setOpen] = useState(false);
  const btnRef = useRef<ViewNode>(null);
  const firstRef = useRef<ViewNode>(null);
  const [focus, setFocus] = useState(false);
  const was = useRef(false);
  useEffect(() => {
    if (!isDom) return undefined;
    if (open) {
      was.current = true;
      // Le panneau s'affiche au rendu suivant : on attend que l'élément existe (jusqu'à ~1 s) au lieu d'un délai fixe, qui échouait quand la machine est chargée.
      let tries = 0;
      let t: ReturnType<typeof setTimeout> | undefined;
      const focusFirst = () => {
        const el = firstRef.current as unknown as HTMLElement | null;
        if (el?.focus) { el.focus(); if (document.activeElement === el) return; }      // `focus()` est sans effet tant que le panneau n'est pas affiché : on vérifie et on réessaie
        if (++tries < 60) t = setTimeout(focusFirst, 16);
      };
      t = setTimeout(focusFirst, 16);
      const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); setOpen(false); } };
      document.addEventListener('keydown', onKey, true);
      return () => { if (t) clearTimeout(t); document.removeEventListener('keydown', onKey, true); };
    }
    if (was.current) { was.current = false; setTimeout(() => (btnRef.current as unknown as HTMLElement | null)?.focus?.(), 0); }
    return undefined;
  }, [open]);
  if (!p.user && !p.onSignIn) return null;
  const name = p.user?.name ?? t('Non connecté');
  return (
    <View style={{ zIndex: zIndex.sheet }}>
      <Pressable ref={btnRef} testID="account-menu" accessibilityRole="button" accessibilityLabel={t(`Menu du compte : ${name}`)} aria-haspopup="menu" aria-expanded={open}
        onPress={() => setOpen((o) => !o)} onFocus={() => setFocus(isKeyboardFocus())} onBlur={() => setFocus(false)}
        style={[{ width: layout.touchTarget, height: layout.touchTarget, borderRadius: layout.touchTarget / 2, backgroundColor: open ? colors.accent : colors.accentSoft, alignItems: 'center', justifyContent: 'center' }, css({ transitionProperty: 'background-color', transitionDuration: reduce ? '0ms' : `${motion.control}ms`, cursor: 'pointer' }), focus ? ringOn : null]}>
        {p.user ? <Text style={{ color: open ? colors.onAccent : colors.accentStrong, fontWeight: '800' }}>{initials(name)}</Text> : <Ionicons name="person-outline" size={iconSizes.md} color={colors.accentStrong} />}
      </Pressable>
      {open ? (
        <>
          <Pressable testID="account-menu-scrim" accessibilityElementsHidden importantForAccessibility="no" onPress={() => setOpen(false)} style={{ position: 'absolute', top: -2000, left: -3000, width: 6000, height: 6000 }} />
          <Animated.View entering={reduce ? undefined : FadeIn.duration(motion.control)} testID="account-menu-panel" {...(isDom ? ({ role: 'menu', 'aria-label': 'Compte' } as object) : {})}
            style={{ position: 'absolute', top: layout.touchTarget + 6, right: 0, minWidth: 240, backgroundColor: colors.surface, borderRadius: radii.lg, borderWidth: borders.thin, borderColor: colors.border, padding: spacing.sm, gap: spacing.xs, ...shadows.raised }}>
            <View style={{ paddingHorizontal: spacing.md, paddingVertical: spacing.sm, gap: 2 }}>
              <Text style={{ fontWeight: '700' }} numberOfLines={1} testID="account-menu-name">{name}</Text>
              {p.user?.detail ? <Text variant="caption" muted numberOfLines={2}>{p.user.detail}</Text> : null}
            </View>
            <View style={{ height: 1, backgroundColor: colors.border }} />
            {p.user && p.onSignOut ? (
              <Pressable ref={firstRef} testID="account-menu-signout" accessibilityRole="menuitem" onPress={() => { setOpen(false); p.onSignOut?.(); }}
                style={({ pressed }) => ({ minHeight: layout.touchTarget, borderRadius: radii.md, flexDirection: 'row', alignItems: 'center', gap: spacing.md, paddingHorizontal: spacing.md, backgroundColor: pressed ? colors.accentSoft : 'transparent' })}>
                <Ionicons name="log-out-outline" size={iconSizes.md} color={colors.ink} /><Text style={{ fontWeight: '600' }}>Se déconnecter</Text>
              </Pressable>
            ) : p.onSignIn ? (
              <Pressable ref={firstRef} testID="account-menu-signin" accessibilityRole="menuitem" onPress={() => { setOpen(false); p.onSignIn?.(); }}
                style={({ pressed }) => ({ minHeight: layout.touchTarget, borderRadius: radii.md, flexDirection: 'row', alignItems: 'center', gap: spacing.md, paddingHorizontal: spacing.md, backgroundColor: pressed ? colors.accentSoft : 'transparent' })}>
                <Ionicons name="log-in-outline" size={iconSizes.md} color={colors.ink} /><Text style={{ fontWeight: '600' }}>Se connecter</Text>
              </Pressable>
            ) : null}
          </Animated.View>
        </>
      ) : null}
    </View>
  );
}

// ---- barre du haut -----------------------------------------------------------------------------------------------------------
function TopBar({ p, bp, onBurger, burgerRef }: { p: ShellProps; bp: Breakpoint; onBurger: () => void; burgerRef: React.RefObject<ViewNode | null> }) {
  const insets = useSafeAreaInsets();
  const [text, setText] = useState('');
  const [sf, setSf] = useState(false);
  const compact = bp !== 'desktop';
  const group = p.items.find((i) => isRouteActive(i.href, p.pathname))?.group;
  const submit = () => { const t = text.trim(); if (t) p.search?.onSubmit(t); };
  const iconBtn = (key: string, icon: IconName, label: string, onPress: () => void, testID?: string, ref?: React.RefObject<ViewNode | null>, badge?: number) => (
    <Pressable key={key} ref={ref} testID={testID} accessibilityRole="button" accessibilityLabel={label} onPress={onPress}
      style={({ pressed }) => ({ width: layout.touchTarget, height: layout.touchTarget, borderRadius: radii.md, alignItems: 'center', justifyContent: 'center', opacity: pressed ? 0.8 : 1 })}>
      <Ionicons name={icon} size={iconSizes.lg} color={colors.ink} />
      {badge ? <View style={{ position: 'absolute', top: 4, right: 2 }}><CountBadge value={badge} /></View> : null}
    </Pressable>
  );
  return (
    <View accessibilityRole="header" testID="topbar"
      style={{ minHeight: layout.topBarHeight + insets.top, paddingTop: insets.top, paddingHorizontal: compact ? spacing.sm : spacing.xl, flexDirection: 'row', alignItems: 'center', gap: spacing.md, backgroundColor: shell.topbar, borderBottomWidth: borders.thin, borderColor: colors.border, zIndex: zIndex.sticky }}>
      {bp === 'desktop' ? null : p.showBack
        ? iconBtn('back', 'arrow-back', t('Retour'), () => p.onBack?.(), 'topbar-back')
        : iconBtn('burger', 'menu', t('Ouvrir le menu'), onBurger, 'burger', burgerRef)}
      {bp === 'desktop' && p.showBack ? iconBtn('back', 'arrow-back', t('Retour'), () => p.onBack?.(), 'topbar-back') : null}
      <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: spacing.sm, flexShrink: 1 }} accessibilityLabel={group ? `${group} / ${p.title}` : p.title}>
        {group && bp === 'desktop' ? <Text style={{ color: colors.inkMuted }} numberOfLines={1} accessibilityElementsHidden>{group} <Text style={{ color: colors.inkMuted }}>/</Text></Text> : null}
        <Text variant="heading" numberOfLines={1} style={{ flexShrink: 1, fontWeight: typography.weight.bold }} testID="topbar-title">{p.title}</Text>
      </View>
      <View style={{ flex: 1 }} />
      {p.search && bp !== 'phone' ? (
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 42, minWidth: 220, maxWidth: 340, flexShrink: 1, flexGrow: 1, borderWidth: sf ? 2 : 1, borderColor: sf ? colors.focus : colors.inputBorder, borderRadius: radii.pill, paddingHorizontal: spacing.md, backgroundColor: colors.surface }}>
          <Ionicons name="search" size={iconSizes.md} color={colors.inkMuted} />
          <TextInput testID={p.search.testID ?? 'topbar-search'} accessibilityLabel={p.search.placeholder} placeholder={p.search.placeholder} placeholderTextColor={colors.inkMuted} value={text}
            onFocus={() => setSf(true)} onBlur={() => setSf(false)}
            onChangeText={setText} onSubmitEditing={submit} returnKeyType="search" style={[{ flex: 1, color: colors.ink, fontSize: typography.size.sm, minHeight: 36 }, isDom ? ({ outlineStyle: 'none' } as object) : null]} />
        </View>
      ) : null}
      {p.search && bp === 'phone' ? iconBtn('search', 'search', p.search.placeholder, () => p.search?.onSubmit(''), 'topbar-search-open') : null}
      {p.alerts ? iconBtn('alerts', 'notifications-outline', p.alerts.label, p.alerts.onPress, p.alerts.testID ?? 'topbar-alerts', undefined, p.alerts.count) : null}
      {bp === 'phone' ? null : <View><LanguageSwitch onChange={p.onLanguageChange} testID="topbar-language" /></View>}
      <ThemeToggle testID="topbar-theme-toggle" />
      <AccountMenu p={p} />
    </View>
  );
}

// ---- tiroir ---------------------------------------------------------------------------------------------------------------------
/**
 * Tiroir modal (jade foncé) : glissement latéral + fond atténué, fermeture par bouton, clic extérieur, Échap (web) et retour Android ; le focus entre dans le tiroir
 * et revient au bouton déclencheur à la fermeture ; l'arrière-plan est rendu inerte pendant l'ouverture (web : attribut `inert`).
 */
function NavigationDrawer({ p, items, open, onClose, restoreRef }: { p: ShellProps; items: NavItem[]; open: boolean; onClose: () => void; restoreRef: React.RefObject<ViewNode | null> }) {
  const reduce = useReducedMotion();
  const progress = useSharedValue(0);
  const [mounted, setMounted] = useState(open);
  const panelRef = useRef<ViewNode>(null);
  const closeRef = useRef<ViewNode>(null);

  useEffect(() => {
    if (open) {
      setMounted(true);
      progress.value = withTiming(1, { duration: reduce ? motion.reduced : motion.drawer, easing: bez(motion.easing.emphasized) });
    } else if (mounted) {
      progress.value = withTiming(0, { duration: reduce ? motion.reduced : motion.drawer - 40, easing: bez(motion.easing.exit) });
      const t = setTimeout(() => setMounted(false), reduce ? 0 : motion.drawer);
      return () => clearTimeout(t);
    }
    return undefined;
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open) return undefined;
    const sub = BackHandler.addEventListener('hardwareBackPress', () => { onClose(); return true; });
    return () => sub.remove();
  }, [open, onClose]);

  useEffect(() => {
    if (!isDom || !open) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); onClose(); return; }
      if (e.key !== 'Tab') return;
      const root = panelRef.current as unknown as HTMLElement | null;
      if (!root) return;
      const f = Array.from(root.querySelectorAll<HTMLElement>('a[href],button,[tabindex]:not([tabindex="-1"]),input')).filter((el) => el.offsetParent !== null);
      if (f.length === 0) return;
      const first = f[0]; const last = f[f.length - 1];
      // Focus encore hors du tiroir (Tab frappé avant la mise au point initiale) : on le fait entrer au lieu de le laisser filer dans la page.
      if (!root.contains(document.activeElement)) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
      else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener('keydown', onKey, true);
    const t = setTimeout(() => (closeRef.current as unknown as HTMLElement | null)?.focus?.(), 30);
    return () => { document.removeEventListener('keydown', onKey, true); clearTimeout(t); };
  }, [open, onClose]);

  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) setTimeout(() => (restoreRef.current as unknown as HTMLElement | null)?.focus?.(), 0);
    wasOpen.current = open;
  }, [open, restoreRef]);

  const panel = useAnimatedStyle(() => ({ transform: [{ translateX: (1 - progress.value) * -layout.drawerWidth }] }));
  const scrim = useAnimatedStyle(() => ({ opacity: progress.value }));
  const insets = useSafeAreaInsets();
  if (!mounted) return null;
  const go = (href: string) => { onClose(); p.onNavigate(href); };
  return (
    <View testID="drawer-root" style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, zIndex: zIndex.drawer }} pointerEvents="box-none">
      <Animated.View style={[{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, backgroundColor: colors.overlay }, scrim]}>
        <Pressable testID="drawer-scrim" accessibilityRole="button" accessibilityLabel={t('Fermer le menu')} onPress={onClose} style={{ flex: 1 }} />
      </Animated.View>
      <Animated.View ref={panelRef as never} testID="drawer" accessibilityViewIsModal accessibilityLabel="Menu"
        {...(isDom ? ({ role: 'dialog', 'aria-modal': true, 'aria-label': 'Menu' } as object) : {})}
        style={[{ position: 'absolute', top: 0, bottom: 0, left: 0, width: layout.drawerWidth, maxWidth: '86%', backgroundColor: shell.sidebar, paddingTop: insets.top + spacing.md, paddingBottom: Math.max(insets.bottom, spacing.md), paddingHorizontal: spacing.md, gap: spacing.md }, panel]}>
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          <BrandMark name={p.brand.name} tagline={p.brand.tagline} tone="dark" />
          <Pressable ref={closeRef} testID="drawer-close" accessibilityRole="button" accessibilityLabel={t('Fermer le menu')} onPress={onClose} style={{ width: layout.touchTarget, height: layout.touchTarget, alignItems: 'center', justifyContent: 'center' }}>
            <Ionicons name="close" size={iconSizes.lg} color={shell.text} />
          </Pressable>
        </View>
        <View style={{ height: 1, backgroundColor: shell.line }} />
        <ScrollView contentContainerStyle={{ gap: spacing.xs }} style={{ flex: 1 }}>
          {items.map((i) => <NavButton key={i.id} item={i} prefix="drawer-" mode="drawer" paintActive active={isRouteActive(i.href, p.pathname)} onPress={() => go(i.href)} />)}
        </ScrollView>
        <LanguageSwitch tone="dark" onChange={p.onLanguageChange} testID="drawer-language" />
        <ProfileBlock user={p.user} onSignIn={p.onSignIn ? () => { onClose(); p.onSignIn?.(); } : undefined} onSignOut={p.onSignOut ? () => { onClose(); p.onSignOut?.(); } : undefined}
          signInTestID={p.signInTestID ? `drawer-${p.signInTestID}` : undefined} signOutTestID={p.signOutTestID ? `drawer-${p.signOutTestID}` : undefined} userTestID={p.userTestID ? `drawer-${p.userTestID}` : undefined} />
      </Animated.View>
    </View>
  );
}

// ---- coque ---------------------------------------------------------------------------------------------------------------------------
export function ResponsiveAppShell(props: ShellProps) {
  const lang = useLang();
  const tr = (s?: string) => (s === undefined ? undefined : t(s, lang));
  const p: ShellProps = {
    ...props, title: t(props.title, lang), brand: { name: props.brand.name, tagline: tr(props.brand.tagline) },
    items: props.items.map((i) => ({ ...i, label: t(i.label, lang), shortLabel: tr(i.shortLabel), group: tr(i.group), note: tr(i.note) })),
    search: props.search && { ...props.search, placeholder: t(props.search.placeholder, lang) }, alerts: props.alerts && { ...props.alerts, label: t(props.alerts.label, lang) },
  };
  const bp = useBreakpoint();
  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const burgerRef = useRef<ViewNode>(null);
  const bodyRef = useRef<ViewNode>(null);
  const closeDrawer = useCallback(() => setDrawerOpen(false), []);

  // Un redimensionnement vers le bureau ferme le tiroir ; la route, la recherche, les filtres et le panier vivent hors de la coque et sont conservés.
  useEffect(() => { if (bp === 'desktop') setDrawerOpen(false); }, [bp]);
  // Arrière-plan inerte pendant l'ouverture du tiroir (web) : ni focus clavier ni lecture d'écran derrière le fond atténué.
  useEffect(() => {
    if (!isDom) return;
    const el = bodyRef.current as unknown as HTMLElement | null;
    if (!el) return;
    if (drawerOpen) { el.setAttribute('inert', ''); el.setAttribute('aria-hidden', 'true'); } else { el.removeAttribute('inert'); el.removeAttribute('aria-hidden'); }
  }, [drawerOpen]);

  const drawerItems = bp === 'phone' ? p.items.filter((i) => !i.bottom) : p.items.filter((i) => i.secondary);
  const showDrawer = bp !== 'desktop';
  return (
    <View testID="app-shell" {...({ dataSet: { breakpoint: bp } } as object)} style={{ flex: 1, backgroundColor: colors.bg, flexDirection: 'row' }}>
      <View ref={bodyRef} style={{ flex: 1, flexDirection: 'row' }}>
        {bp === 'desktop' ? <Sidebar p={p} collapsed={collapsed} setCollapsed={setCollapsed} /> : null}
        {bp === 'tablet' ? <Sidebar p={p} collapsed forced /> : null}
        <View style={{ flex: 1 }}>
          <TopBar p={p} bp={bp} onBurger={() => setDrawerOpen(true)} burgerRef={burgerRef} />
          <View role="main" testID="main" style={{ flex: 1 }}>{p.children}</View>
          {bp === 'phone' ? <MobileBottomBar p={p} /> : null}
        </View>
      </View>
      {showDrawer ? <NavigationDrawer p={p} items={drawerItems} open={drawerOpen} onClose={closeDrawer} restoreRef={burgerRef} /> : null}
    </View>
  );
}
