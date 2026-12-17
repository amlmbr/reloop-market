/**
 * Thème clair / sombre (web) : choix de l'utilisateur mémorisé dans le navigateur (`localStorage`, en essai/erreur : navigation privée ou stockage bloqué = on suit simplement le système),
 * « système » par défaut. Le thème se change À L'EXÉCUTION : on pose `data-theme` sur <html> et les variables CSS `--rl-*` (voir `themeCss()` des jetons) font le reste, sans re-rendre les composants.
 * Transition douce de 220 ms (`rl-theme-anim`) seulement pendant le basculement, supprimée si l'utilisateur réduit les animations.
 * Hors web (natif, tests) : aucun effet, le thème clair est utilisé.
 */
import React from 'react';
import { Pressable, Text as RNText, View, type StyleProp, type ViewStyle } from 'react-native';
import Animated, { useAnimatedStyle, useReducedMotion, useSharedValue, withTiming } from 'react-native-reanimated';
import Svg, { Circle, Line, Path } from 'react-native-svg';
import { colors, lightColors, motion, radii, spacing, themeCss, type ThemeName } from '@reloop/design-tokens';
import { isKeyboardFocus } from './focus';
import { t } from './i18n';

export type ThemeMode = ThemeName | 'system';
export const THEME_STORAGE_KEY = 'reloop-theme';

type Dom = { documentElement: HTMLElement; getElementById(id: string): HTMLElement | null; createElement(tag: string): HTMLElement; head: HTMLElement; querySelector(sel: string): HTMLElement | null };
const dom = (): Dom | undefined => (globalThis as { document?: Dom }).document;
const prefersDark = (): boolean => { try { return !!(globalThis as { matchMedia?: (q: string) => { matches: boolean } }).matchMedia?.('(prefers-color-scheme: dark)').matches; } catch { return false; } };
const prefersReducedMotion = (): boolean => { try { return !!(globalThis as { matchMedia?: (q: string) => { matches: boolean } }).matchMedia?.('(prefers-reduced-motion: reduce)').matches; } catch { return false; } };

let mode: ThemeMode = 'system';
let installed = false;
const listeners = new Set<() => void>();

export const resolveTheme = (m: ThemeMode): ThemeName => (m === 'system' ? (prefersDark() ? 'dark' : 'light') : m);

function readStored(): ThemeMode {
  try {
    const v = (globalThis as { localStorage?: { getItem(k: string): string | null } }).localStorage?.getItem(THEME_STORAGE_KEY);
    return v === 'light' || v === 'dark' || v === 'system' ? v : 'system';
  } catch { return 'system'; }
}

function apply(animate: boolean): void {
  const d = dom();
  if (!d) return;
  const root = d.documentElement;
  if (animate && !prefersReducedMotion()) {
    root.classList.add('rl-theme-anim');
    setTimeout(() => root.classList.remove('rl-theme-anim'), motion.slow + 40);
  }
  const resolved = resolveTheme(mode);
  root.setAttribute('data-theme', resolved);
  d.querySelector('meta[name="theme-color"]')?.setAttribute('content', resolved === 'dark' ? '#0E1512' : lightColors.bg);
}

/** À appeler UNE fois au démarrage de l'application (module racine) : injecte les variables CSS, lit le choix mémorisé et applique le thème avant le premier rendu. */
export function installTheme(): void {
  const d = dom();
  if (!d || installed) return;
  installed = true;
  const style = d.createElement('style');
  style.id = 'rl-theme-css';
  style.textContent = themeCss()
    + 'html,body{background-color:var(--rl-bg,#F8F5EC);color:var(--rl-ink,#172033)}'
    + '.rl-theme-anim,.rl-theme-anim *{transition:background-color 220ms ease,color 220ms ease,border-color 220ms ease,fill 220ms ease,stroke 220ms ease!important}'
    + '@media (prefers-reduced-motion:reduce){.rl-theme-anim,.rl-theme-anim *{transition:none!important}}';
  d.head.appendChild(style);
  mode = readStored();
  apply(false);
  try { (globalThis as { matchMedia?: (q: string) => { addEventListener?: (e: string, f: () => void) => void } }).matchMedia?.('(prefers-color-scheme: dark)').addEventListener?.('change', () => { if (mode === 'system') { apply(true); notify(); } }); } catch { /* sans suivi du système */ }
}

const notify = () => listeners.forEach((l) => l());

export function setThemeMode(next: ThemeMode): void {
  mode = next;
  try { (globalThis as { localStorage?: { setItem(k: string, v: string): void } }).localStorage?.setItem(THEME_STORAGE_KEY, next); } catch { /* choix non mémorisé : valable pour cette session */ }
  apply(true);
  notify();
}

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const snapshot = () => `${mode}|${resolveTheme(mode)}`;

export function useTheme(): { mode: ThemeMode; theme: ThemeName; setMode: (m: ThemeMode) => void; toggle: () => void } {
  const snap = React.useSyncExternalStore(subscribe, snapshot, () => 'system|light');
  const [m, t] = snap.split('|') as [ThemeMode, ThemeName];
  return { mode: m, theme: t, setMode: setThemeMode, toggle: () => setThemeMode(t === 'dark' ? 'light' : 'dark') };
}

/** Bouton clair / sombre : soleil ↔ lune avec rotation (réduite à rien si l'utilisateur réduit les animations). `labeled` : affiche aussi le texte (pages de connexion). */
export function ThemeToggle({ testID = 'theme-toggle', labeled = false, style }: { testID?: string; labeled?: boolean; style?: StyleProp<ViewStyle> }) {
  const { theme, toggle } = useTheme();
  const reduce = useReducedMotion();
  const dark = theme === 'dark';
  const turn = useSharedValue(dark ? 1 : 0);
  React.useEffect(() => { turn.value = reduce ? (dark ? 1 : 0) : withTiming(dark ? 1 : 0, { duration: motion.panel }); }, [dark, reduce, turn]);
  const spin = useAnimatedStyle(() => ({ transform: [{ rotate: `${turn.value * 360}deg` }, { scale: 1 - 0.08 * Math.sin(turn.value * Math.PI) }] }));
  const [focused, setFocused] = React.useState(false);
  const ink = colors.ink;
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={t(dark ? 'Passer au thème clair' : 'Passer au thème sombre')}
      aria-pressed={dark}
      onPress={toggle}
      onFocus={() => setFocused(isKeyboardFocus())}
      onBlur={() => setFocused(false)}
      style={({ hovered, pressed }: { hovered?: boolean; pressed: boolean }) => [{
        minHeight: 40, minWidth: 40, paddingHorizontal: labeled ? spacing.md : 0, borderRadius: radii.pill, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: spacing.sm,
        borderWidth: 1, borderColor: focused ? colors.focus : colors.border, backgroundColor: hovered || pressed ? colors.accentSoft : colors.surface,
        ...(focused ? { outlineWidth: 2, outlineColor: colors.focus, outlineStyle: 'solid', outlineOffset: 2 } : {}),
      } as object, style]}
    >
      <Animated.View style={spin}>
        <Svg width={20} height={20} viewBox="0 0 24 24" fill="none" stroke={ink} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
          {dark ? (
            <>
              <Circle cx={12} cy={12} r={4} />
              {[[12, 2, 12, 4], [12, 20, 12, 22], [2, 12, 4, 12], [20, 12, 22, 12], [4.9, 4.9, 6.3, 6.3], [17.7, 17.7, 19.1, 19.1], [4.9, 19.1, 6.3, 17.7], [17.7, 6.3, 19.1, 4.9]].map(([a, b, c, d], i) => <Line key={i} x1={a} y1={b} x2={c} y2={d} />)}
            </>
          ) : <Path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />}
        </Svg>
      </Animated.View>
      {labeled ? <View><RNText style={{ color: ink, fontWeight: '600', fontSize: 14 }}>{dark ? 'Thème sombre' : 'Thème clair'}</RNText></View> : null}
    </Pressable>
  );
}
