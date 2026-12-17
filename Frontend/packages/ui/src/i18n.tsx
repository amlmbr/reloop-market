/**
 * Français / English pour l'INTERFACE des deux applications. La phrase française écrite dans le code sert de clé ; le dictionnaire anglais (locales/en.ts) est écrit à la main dans le dépôt.
 * Traductions rédigées par l'assistant de développement, NON relues par un traducteur. Aucune traduction automatique à l'exécution : un texte absent du dictionnaire reste en français.
 * Les descriptions et noms de produits, références, identifiants et valeurs saisies ne sont pas des textes d'interface : ils ne sont pas dans le dictionnaire.
 *
 * Préférence : le choix explicite le plus RÉCENT gagne. Il est mémorisé sur l'appareil (localStorage, web) ; connecté, il est aussi enregistré sur le compte, et le plus récent des deux
 * est appliqué à la connexion. Hors web (natif), le choix n'est gardé que le temps de la session (aucun stockage ajouté).
 */
import React from 'react';
import { Platform, Pressable, Text as RNText, View } from 'react-native';
import { borders, colors, radii, setDisplayLocale, spacing, typography } from '@reloop/design-tokens';
import { isKeyboardFocus } from './focus';
import { EN, EN_PATTERNS } from './locales/en';

export type Lang = 'fr' | 'en';
export interface LanguageChoice { lang: Lang; at: number }
export const LANG_STORAGE_KEY = 'reloop.lang';

type Storage = { getItem(k: string): string | null; setItem(k: string, v: string): void };
const storage = (): Storage | undefined => { try { return (globalThis as { localStorage?: Storage }).localStorage; } catch { return undefined; } };
const htmlElement = (): { setAttribute(n: string, v: string): void } | undefined => (globalThis as { document?: { documentElement?: { setAttribute(n: string, v: string): void } } }).document?.documentElement;

let choice: LanguageChoice = { lang: 'fr', at: 0 };
const listeners = new Set<() => void>();
const publish = () => { setDisplayLocale(choice.lang === 'en' ? 'en-GB' : 'fr-FR'); htmlElement()?.setAttribute('lang', choice.lang); listeners.forEach((l) => l()); };

export const getLang = (): Lang => choice.lang;
export const languageChoice = (): LanguageChoice => choice;
export const localeTag = (lang: Lang = choice.lang): string => (lang === 'en' ? 'en-GB' : 'fr-FR');

/** À appeler une fois au démarrage, avant le premier rendu. Le français reste la langue par défaut : la langue du navigateur ne décide pas à la place de l'utilisateur. */
export function installLanguage(): void {
  try {
    const v = JSON.parse(storage()?.getItem(LANG_STORAGE_KEY) ?? 'null') as Partial<LanguageChoice> | null;
    if (v && (v.lang === 'fr' || v.lang === 'en')) choice = { lang: v.lang, at: Number(v.at) || 0 };
  } catch { /* valeur illisible : français */ }
  publish();
}

export function setLang(lang: Lang, at: number = Date.now()): void {
  choice = { lang, at };
  try { storage()?.setItem(LANG_STORAGE_KEY, JSON.stringify(choice)); } catch { /* stockage bloqué : le choix vaut pour la session */ }
  publish();
}

/** Applique la préférence du compte si elle est plus récente que celle de l'appareil. Renvoie `true` si c'est l'appareil qui fait foi (à enregistrer sur le compte). */
export function adoptSavedLanguage(saved: { language?: string | null; updatedAt?: string | null } | null | undefined): boolean {
  const at = saved?.updatedAt ? Date.parse(saved.updatedAt) : 0;
  if (saved && (saved.language === 'fr' || saved.language === 'en') && at > choice.at) { setLang(saved.language, at); return false; }
  return choice.at > 0 && choice.lang !== saved?.language;
}

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
export const useLang = (): Lang => React.useSyncExternalStore(subscribe, getLang, getLang);

/** Traduit une phrase d'interface. Les espaces de bord sont conservés (textes coupés autour d'une valeur). */
export function t(text: string, lang: Lang = choice.lang): string {
  if (lang === 'fr' || !text) return text;
  const core = text.trim();
  if (!core) return text;
  const exact = EN[core];
  if (exact !== undefined) return text.replace(core, () => exact);
  for (const [pattern, out] of EN_PATTERNS) {
    if (pattern.test(core)) { const done = core.replace(pattern, out as never); return text.replace(core, () => done); }
  }
  return text;
}

/** Enfants d'un composant de texte : chaque segment littéral est traduit ; les éléments imbriqués se traduisent eux-mêmes. */
export function translateNode(node: React.ReactNode, lang: Lang): React.ReactNode {
  if (lang === 'fr') return node;
  if (typeof node === 'string') return t(node, lang);
  return Array.isArray(node) ? node.map((n) => translateNode(n, lang)) : node;
}

/** Sélecteur « Français / English » : accessible au clavier et au toucher, l'état choisi est dit (pas seulement coloré). */
export function LanguageSwitch({ onChange, tone = 'light', testID = 'language-switch' }: { onChange?: (lang: Lang) => void; tone?: 'light' | 'dark'; testID?: string }) {
  const lang = useLang();
  const [focused, setFocused] = React.useState<Lang | null>(null);
  const ink = tone === 'dark' ? '#FFFFFF' : colors.ink;
  return (
    <View testID={testID} role="group" aria-label="Langue / Language" style={{ flexDirection: 'row', borderWidth: borders.thin, borderColor: tone === 'dark' ? '#FFFFFF66' : colors.borderStrong, borderRadius: radii.pill, padding: 2, gap: 2, alignSelf: 'flex-start' }}>
      {([['fr', 'FR', 'Français'], ['en', 'EN', 'English']] as const).map(([value, short, name]) => (
        <Pressable key={value} testID={`lang-${value}`} accessibilityRole="button" accessibilityLabel={name} aria-pressed={lang === value}
          onPress={() => { setLang(value); onChange?.(value); }} onFocus={() => setFocused(isKeyboardFocus() ? value : null)} onBlur={() => setFocused(null)}
          style={[{ minHeight: 40, minWidth: 40, alignItems: 'center', justifyContent: 'center', borderRadius: radii.pill, paddingHorizontal: spacing.sm, backgroundColor: lang === value ? colors.mint : 'transparent' },
            focused === value && Platform.OS === 'web' ? ({ outlineStyle: 'solid', outlineWidth: 3, outlineColor: colors.focus } as object) : null]}>
          <RNText style={{ color: lang === value ? '#10231C' : ink, fontSize: typography.size.sm, fontWeight: lang === value ? '800' : '600' }}>{short}</RNText>
        </Pressable>
      ))}
    </View>
  );
}

export interface SavedPreferences { language?: string | null; theme?: string | null; updated_at?: string | null }

/**
 * Accorde l'appareil et le compte : à la connexion, le choix le plus récent est appliqué (et enregistré si c'est celui de l'appareil) ; ensuite chaque changement est enregistré.
 * Un échec (service indisponible) reste silencieux : la préférence de l'appareil continue de s'appliquer.
 */
export function useAccountLanguage(signedIn: boolean, load: () => Promise<SavedPreferences>, save: (body: { language: Lang; chosen_at: string }) => Promise<unknown>): void {
  const lang = useLang();
  const synced = React.useRef<boolean>(false);
  const io = React.useRef({ load, save });
  io.current = { load, save };
  React.useEffect(() => {
    if (!signedIn) { synced.current = false; return undefined; }
    let alive = true;
    io.current.load().then((saved) => {
      if (!alive) return;
      const deviceWins = adoptSavedLanguage({ language: saved.language, updatedAt: saved.updated_at });
      synced.current = true;
      if (deviceWins) void io.current.save({ language: getLang(), chosen_at: new Date(languageChoice().at).toISOString() }).catch(() => {});
    }).catch(() => { /* compte injoignable : la préférence de l'appareil s'applique */ });
    return () => { alive = false; };
  }, [signedIn]);
  React.useEffect(() => {
    if (signedIn && synced.current && languageChoice().at > 0) void io.current.save({ language: lang, chosen_at: new Date(languageChoice().at).toISOString() }).catch(() => {});
  }, [lang, signedIn]);
}
