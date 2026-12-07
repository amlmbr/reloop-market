/**
 * Palette propre à l'écran « Mes réparations » (fond ivoire, vert jade, bordures fines), d'après les maquettes.
 * Elle ne remplace PAS les jetons globaux (@reloop/design-tokens) : la coque, la barre latérale et les autres écrans gardent leur direction.
 * Fichier sans dépendance React : les rapports de contraste WCAG sont vérifiés par `rules.test.ts`.
 */
import { colors, status } from '@reloop/design-tokens';

/** Valeurs CLAIRES d'origine (maquettes) : servent aux tests de contraste. */
export const jadeHex = {
  ivory: '#F8F5EC',      // fond de page
  surface: '#FFFFFF',    // cartes
  line: '#D9D4C3',       // bordure fine
  lineSelected: '#0F6B4F',
  jade: '#0F6B4F',       // boutons, coches, étape active
  jadeDark: '#0B5640',   // survol / appui
  jadeSoft: '#E1F0E7',   // puces et cartes sélectionnées
  jadeMist: '#EEF6EC',   // début du dégradé de l'en-tête
  onJade: '#FFFFFF',
  ink: '#172033',
  inkMuted: '#566176',
  danger: '#7F1D1D',
  dangerSoft: '#FEE2E2',
  focus: '#0B5640',
} as const;

/** Palette de l'écran, THÉMATISÉE : suit le thème clair / sombre choisi (jetons globaux) ; les valeurs `jadeHex` restent la référence claire vérifiée par les tests. */
export const jade = {
  ivory: colors.bg, surface: colors.surface, line: colors.border, lineSelected: colors.accent, jade: colors.accent, jadeDark: colors.accentStrong,
  jadeSoft: colors.accentSoft, jadeMist: colors.accentSoft, onJade: colors.onAccent, ink: colors.ink, inkMuted: colors.inkMuted,
  danger: status.danger.fg, dangerSoft: status.danger.bg, focus: colors.focus,
} as const;

/** Paires texte / fond utilisées par l'écran, avec le seuil WCAG AA visé (4,5 pour le texte courant, 3 pour un composant graphique). */
export const jadePairs: { name: string; fg: string; bg: string; min: number }[] = [
  { name: 'texte sur ivoire', fg: jadeHex.ink, bg: jadeHex.ivory, min: 4.5 },
  { name: 'texte secondaire sur ivoire', fg: jadeHex.inkMuted, bg: jadeHex.ivory, min: 4.5 },
  { name: 'texte secondaire sur carte', fg: jadeHex.inkMuted, bg: jadeHex.surface, min: 4.5 },
  { name: 'bouton principal', fg: jadeHex.onJade, bg: jadeHex.jade, min: 4.5 },
  { name: 'bouton principal appuyé', fg: jadeHex.onJade, bg: jadeHex.jadeDark, min: 4.5 },
  { name: 'texte jade sur puce', fg: jadeHex.jadeDark, bg: jadeHex.jadeSoft, min: 4.5 },
  { name: 'texte sur carte sélectionnée', fg: jadeHex.ink, bg: jadeHex.jadeSoft, min: 4.5 },
  { name: 'texte jade sur carte', fg: jadeHex.jade, bg: jadeHex.surface, min: 4.5 },
  { name: 'erreur', fg: jadeHex.danger, bg: jadeHex.dangerSoft, min: 4.5 },
  { name: 'bordure de carte sélectionnée sur ivoire (non-texte)', fg: jadeHex.lineSelected, bg: jadeHex.ivory, min: 3 },
  { name: 'anneau de focus sur ivoire (non-texte)', fg: jadeHex.focus, bg: jadeHex.ivory, min: 3 },
];
