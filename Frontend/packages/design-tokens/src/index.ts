/**
 * Design tokens ReLoop Market. Direction (refonte 2026-11-07, d'après les maquettes) : fond ivoire, vert jade, barre latérale jade foncé à ligne active menthe,
 * bordures fines, cartes arrondies, micro-animations utiles. Univers : réparation professionnelle, pièces techniques, circularité.
 * Les paires texte/fond sont vérifiées par un test de contraste WCAG AA (contrast.test.ts) : toute modification qui
 * passerait sous 4,5:1 (texte courant) fait échouer le test.
 * Les accents teal et citron servent de décor (pastilles, dégradés, surlignage) : le TEXTE n'utilise que `secondaryStrong` ou `ink`.
 * Aucune ressource tierce : couleurs et métriques créées pour ce projet.
 */

export const lightColors = {
  ink: '#172033',          // texte et contours forts
  inkMuted: '#566176',     // texte secondaire (≥ 4,5:1 sur bg et surface)
  bg: '#F8F5EC',           // ivoire
  surface: '#FFFFFF',
  surfaceAlt: '#EFEBDD',
  border: '#D9D4C3',       // contour fin (décor)
  borderStrong: '#0B5640', // contour net des composants importants (jade foncé ; ≥ 3:1 sur ivoire et blanc)
  inputBorder: '#7F8C84',  // bordure des champs de saisie : ≥ 3:1 sur fond clair (composant d'interface, WCAG 1.4.11)
  accent: '#0F6B4F',       // vert jade
  accentStrong: '#0B5640', // texte accentué sur fond clair / accentSoft
  accentSoft: '#E1F0E7',
  onAccent: '#FFFFFF',
  secondary: '#13BFA6',    // teal : décor et dégradés uniquement (jamais en texte)
  secondaryStrong: '#0B6B5E', // teal lisible en texte sur fond clair
  secondarySoft: '#D9F6F1',
  highlight: '#DFFF70',    // citron : surlignage ponctuel, toujours avec du texte `ink`
  ember: '#F2A93B',        // ambre : accent THERMIQUE décoratif (dégradé d'accueil) ; jamais en texte, jamais un statut
  coral: '#E8765A',        // corail : accent thermique décoratif, mêmes limites
  emberStrong: '#8A4A0B',  // ambre lisible en TEXTE sur ivoire et blanc (≥ 4,5:1, vérifié par contrast.test.ts)
  mint: '#BFE8CF',         // menthe : surfaces secondaires (légendes, encadrés)
  focus: '#0B5640',        // anneau de focus (non-texte : ≥ 3:1)
  overlay: 'rgba(23, 32, 51, 0.52)',
  disabledBg: '#E3E1D6',
  disabledFg: '#5B6478',   // texte désactivé : reste ≥ 4,5:1 sur disabledBg
} as const;

/** Thème SOMBRE : mêmes rôles, valeurs réglées pour rester ≥ 4,5:1 (texte) et ≥ 3:1 (contours, focus) ; vérifié par contrast.test.ts. */
export const darkColors = {
  ink: '#E9EEF2',
  inkMuted: '#A9B4C2',
  bg: '#0E1512',           // vert-noir profond
  surface: '#16201B',
  surfaceAlt: '#1D2B24',
  border: '#2C3B33',
  borderStrong: '#5FB894', // jade clair : contour net sur fond sombre
  inputBorder: '#7E9A8C',
  accent: '#3FBF8F',       // jade éclairci : boutons (texte `onAccent` sombre dessus)
  accentStrong: '#7FE0B5', // texte accentué sur fond sombre
  accentSoft: '#17372B',
  onAccent: '#06241A',
  secondary: '#13BFA6',
  secondaryStrong: '#5FD9C6',
  secondarySoft: '#143A35',
  highlight: '#DFFF70',
  ember: '#F2A93B',
  coral: '#E8765A',
  emberStrong: '#F4C27A',
  mint: '#1F4A3A',
  focus: '#7FE0B5',
  overlay: 'rgba(0, 0, 0, 0.62)',
  disabledBg: '#24302A',
  disabledFg: '#93A39A',
} as const;

export type ThemeName = 'light' | 'dark';

const hasDom = typeof (globalThis as { document?: unknown }).document !== 'undefined';

/**
 * Valeurs « thématisées » : sur le web, chaque couleur devient `var(--rl-<nom>, <valeur claire>)` — le thème (clair / sombre) se change donc À L'EXÉCUTION en posant
 * `data-theme` sur <html>, sans re-rendre aucun composant ; hors web (natif, tests), la valeur claire est utilisée telle quelle.
 */
function themed<T extends Record<string, string>>(light: T, prefix = ''): { [K in keyof T]: string } {
  return Object.fromEntries(Object.entries(light).map(([k, v]) => [k, hasDom ? `var(--rl-${prefix}${k}, ${v})` : v])) as { [K in keyof T]: string };
}

/** Couleurs de l'interface : thématisées (voir `themed`). Les valeurs brutes sont `lightColors` et `darkColors`. */
export const colors = themed(lightColors);


/** Coque (barre latérale jade foncé) : ligne active menthe, texte clair ; paires vérifiées par contrast.test.ts. */
export const lightShell = {
  sidebar: '#0B3D2E', sidebarDeep: '#082E23', text: '#E7F2EC', muted: '#A9C7B8', line: 'rgba(231, 242, 236, 0.16)',
  active: '#BFE8CF', onActive: '#0B3D2E', hover: 'rgba(231, 242, 236, 0.10)', focus: '#BFE8CF',
  topbar: '#FBF9F2',
} as const;

export const darkShell = {
  sidebar: '#07130F', sidebarDeep: '#050D0A', text: '#E7F2EC', muted: '#9DBDAE', line: 'rgba(231, 242, 236, 0.16)',
  active: '#BFE8CF', onActive: '#0B3D2E', hover: 'rgba(231, 242, 236, 0.10)', focus: '#BFE8CF',
  topbar: '#101915',
} as const;

export const shell = themed(lightShell, 'shell-');


/** Dégradés (début → fin). Le texte posé dessus est `onGradient` (blanc) : contraste vérifié sur les DEUX extrémités. */
export const gradients = {
  hero: ['#0F6B4F', '#0A4A38'] as const,   // jade → jade foncé
  /** Dégradé THERMIQUE de l'accueil (matière, remise en circulation) : jade profond → menthe → ambre. Décor uniquement : il n'indique ni stock, ni température, ni alerte. Le texte posé dessus reste sur la zone jade (voir HomeHero). */
  thermal: ['#0A4A38', '#0F6B4F', '#2FA886', '#BFE8CF', '#F2A93B'] as const,
  accent: ['#0F6B4F', '#127A5B'] as const,
  onGradient: '#FFFFFF',
} as const;

/** Couleurs de statut : toujours un texte (fg) ET un fond (bg) assortis, jamais la couleur seule pour porter le sens. */
export const lightStatus = {
  success: { fg: '#14532D', bg: '#DCFCE7' },
  warning: { fg: '#7C2D12', bg: '#FEF3C7' },
  danger: { fg: '#7F1D1D', bg: '#FEE2E2' },
  info: { fg: '#1E3A8A', bg: '#DBEAFE' },
  neutral: { fg: '#1F2937', bg: '#E5E7EB' },
} as const;

export const darkStatus = {
  success: { fg: '#86EFAC', bg: '#0F2E1B' },
  warning: { fg: '#FCD34D', bg: '#3A2A07' },
  danger: { fg: '#FCA5A5', bg: '#3B1212' },
  info: { fg: '#93C5FD', bg: '#12264A' },
  neutral: { fg: '#D1D5DB', bg: '#2A313A' },
} as const;

/** Statuts thématisés : `status.success.fg` / `.bg` suivent le thème actif (web). */
export const status = Object.fromEntries(Object.entries(lightStatus).map(([tone, v]) => [tone, {
  fg: hasDom ? `var(--rl-status-${tone}-fg, ${v.fg})` : v.fg,
  bg: hasDom ? `var(--rl-status-${tone}-bg, ${v.bg})` : v.bg,
}])) as unknown as { [K in keyof typeof lightStatus]: { fg: string; bg: string } };

/** Feuille de variables CSS des deux thèmes (web) : `:root` = clair ; `[data-theme="dark"]` = sombre ; sans choix explicite, suit `prefers-color-scheme`. */
export function themeCss(): string {
  const vars = (c: Record<string, string>, s: Record<string, string>, st: Record<string, { fg: string; bg: string }>) =>
    [...Object.entries(c).map(([k, v]) => `--rl-${k}:${v}`), ...Object.entries(s).map(([k, v]) => `--rl-shell-${k}:${v}`),
      ...Object.entries(st).flatMap(([k, v]) => [`--rl-status-${k}-fg:${v.fg}`, `--rl-status-${k}-bg:${v.bg}`])].join(';');
  const light = vars(lightColors, lightShell, lightStatus);
  const dark = vars(darkColors, darkShell, darkStatus);
  return `:root{${light};color-scheme:light}`
    + `@media (prefers-color-scheme:dark){:root:not([data-theme]){${dark};color-scheme:dark}}`
    + `:root[data-theme="light"]{${light};color-scheme:light}`
    + `:root[data-theme="dark"]{${dark};color-scheme:dark}`;
}


export type StatusTone = keyof typeof status;

export const typography = {
  // Police système : aucune police embarquée (aucune licence à vérifier, caractères français garantis, rendu natif sur chaque plateforme).
  family: { sans: 'System', mono: 'Courier' },
  size: { xs: 12, sm: 14, md: 16, lg: 18, xl: 22, xxl: 28, display: 36 },
  weight: { regular: '400', medium: '500', bold: '700', black: '800' },
  lineHeight: { tight: 1.2, normal: 1.45 },
} as const;

/** Échelle d'espacement : 4, 8, 12, 16, 24, 32, 48. */
export const spacing = { xxs: 2, xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32, xxxl: 48 } as const;

export const radii = { sm: 8, md: 12, lg: 16, xl: 20, pill: 999 } as const;

export const borders = { thin: 1, strong: 2 } as const;

export const iconSizes = { sm: 16, md: 20, lg: 24, xl: 32 } as const;

export const shadows = {
  card: { shadowColor: '#172033', shadowOpacity: 0.08, shadowRadius: 8, shadowOffset: { width: 0, height: 2 }, elevation: 2 },
  raised: { shadowColor: '#172033', shadowOpacity: 0.16, shadowRadius: 16, shadowOffset: { width: 0, height: 6 }, elevation: 6 },
  /** Ombre décalée « brutaliste » : réservée aux boutons principaux et aux cartes sélectionnées, jamais à chaque cellule. */
  offset: { shadowColor: '#172033', shadowOpacity: 1, shadowRadius: 0, shadowOffset: { width: 3, height: 3 }, elevation: 0 },
} as const;

/** Couches d'affichage (z-index) : une seule échelle pour la coque, le tiroir, les feuilles et les messages. */
export const zIndex = { base: 0, sticky: 10, bar: 20, scrim: 30, drawer: 40, sheet: 50, toast: 60 } as const;

/**
 * Mouvement. Durées en ms (choix de design, pas des mesures de performance) ; `reduced` s'applique si l'utilisateur réduit les animations.
 * `easing` : points de contrôle d'une courbe cubic-bezier (utilisés par Easing.bezier et par les transitions CSS web).
 */
export const motion = {
  instant: 0, press: 120, fast: 120, favorite: 180, normal: 220, drawer: 260, page: 220, slow: 360, reduced: 0,
  /** Durées PARTAGÉES : contrôles (boutons, sélections) 120–160 ms ; panneaux (barre latérale, feuilles, graphiques) 180–260 ms. */
  control: 140, panel: 220,
  easing: { standard: [0.2, 0, 0, 1], emphasized: [0.3, 0, 0, 1], exit: [0.4, 0, 1, 1] } as { standard: number[]; emphasized: number[]; exit: number[] },
} as const;

/** Seuils de largeur (unités logiques) : téléphone < 768, tablette 768–1023, bureau ≥ 1024. Une seule source pour toutes les coques. */
export const breakpoints = { tablet: 768, desktop: 1024 } as const;
export type Breakpoint = 'phone' | 'tablet' | 'desktop';
export const breakpointFor = (width: number): Breakpoint => (width >= breakpoints.desktop ? 'desktop' : width >= breakpoints.tablet ? 'tablet' : 'phone');

export const layout = {
  touchTarget: 44, contentMaxWidth: 1120, breakpoints,
  sidebarWidth: 248, sidebarRailWidth: 72, topBarHeight: 60, bottomBarHeight: 60, drawerWidth: 304,
} as const;

/** Statut de commande -> libellé français + teinte. Source unique pour les deux applications. */
export const orderStatus: Record<string, { label: string; tone: StatusTone }> = {
  PENDING: { label: 'En cours de création', tone: 'neutral' },
  STOCK_RESERVED: { label: 'Stock réservé', tone: 'info' },
  PAYMENT_PENDING: { label: 'Paiement en cours de vérification', tone: 'warning' },
  PAID: { label: 'Payée', tone: 'success' },
  PREPARING: { label: 'En préparation', tone: 'info' },
  SHIPPED: { label: 'Expédiée', tone: 'info' },
  DELIVERED: { label: 'Livrée', tone: 'success' },
  PAYMENT_FAILED: { label: 'Paiement refusé', tone: 'danger' },
  CANCELLED: { label: 'Annulée', tone: 'danger' },
  COMPENSATION_PENDING: { label: 'Annulation en cours', tone: 'warning' },
  CANCELLING: { label: 'Annulation en cours (remboursement)', tone: 'warning' },
  RETURNED: { label: 'Retournée', tone: 'neutral' },
};

/** Statut de demande de réparation -> libellé + teinte (source unique pour les deux applications). */
export const repairStatus: Record<string, { label: string; tone: StatusTone }> = {
  SUBMITTED: { label: 'Recherche à relancer', tone: 'warning' },
  MATCHED: { label: 'Propositions disponibles', tone: 'info' },
  NO_MATCH: { label: 'Aucune pièce correspondante', tone: 'neutral' },
  ACCEPTED: { label: 'Pièce réservée', tone: 'success' },
  COMPLETED: { label: 'Réparation terminée', tone: 'success' },
  CANCELLED: { label: 'Annulée', tone: 'danger' },
};

export const unitStatus: Record<string, { label: string; tone: StatusTone }> = {
  PENDING_QC: { label: 'En attente de contrôle', tone: 'warning' },
  IN_STOCK: { label: 'Certifié en stock', tone: 'success' },
  RESERVED: { label: 'Réservé', tone: 'info' },
  INSTALLED: { label: 'Installé', tone: 'neutral' },
  REJECTED: { label: 'Rejeté', tone: 'danger' },
};

/** Secteur d'usage des pièces (libellés affichés ; `null` côté données = « Non renseigné »). */
export const sectorLabel: Record<string, string> = {
  AUTOMOTIVE: 'Automobile',
  AERONAUTICS: 'Aéronautique civile',
  INDUSTRIAL: 'Industrie et maintenance',
  RAIL: 'Ferroviaire',
  MARITIME: 'Maritime et naval',
  HOME_APPLIANCES: 'Électroménager',
  AGRICULTURE: 'Agriculture',
  CONSTRUCTION: 'Construction',
  OTHER: 'Autres secteurs',
};

/** Disponibilité d'un réparateur partenaire et avancement de son intervention (ADR-044). */
export const availabilityLabel: Record<string, { label: string; tone: StatusTone }> = {
  AVAILABLE: { label: 'Disponible', tone: 'success' },
  LIMITED: { label: 'Disponibilité limitée', tone: 'warning' },
  UNAVAILABLE: { label: 'Indisponible', tone: 'danger' },
};
export const assignmentStatus: Record<string, { label: string; tone: StatusTone; customerText: string }> = {
  CONTACTED: { label: 'Réparateur contacté', tone: 'info', customerText: "ReLoop a contacté un réparateur partenaire de votre secteur. Nous attendons sa réponse." },
  ACCEPTED: { label: 'Intervention acceptée', tone: 'success', customerText: "Le réparateur a accepté votre demande. Ses coordonnées de contact sont ci-dessous." },
  IN_PROGRESS: { label: 'Réparation en cours', tone: 'info', customerText: 'Le réparateur travaille sur votre équipement.' },
  COMPLETED: { label: 'Réparation terminée', tone: 'success', customerText: 'Le réparateur a terminé l\'intervention.' },
  DECLINED: { label: 'Réparateur indisponible', tone: 'warning', customerText: "Ce réparateur n'a pas pu prendre la demande ; ReLoop en contacte un autre." },
  CANCELLED: { label: 'Intervention annulée', tone: 'neutral', customerText: "L'intervention a été annulée." },
};

/** Catégories de pièces : libellé au singulier (légendes de photos et de fiches). */
export const categorySingular: Record<string, string> = { PUMP: 'Pompe', ELECTRONIC_BOARD: 'Carte électronique', MOTOR: 'Moteur', SENSOR: 'Capteur', ACCESSORY: 'Accessoire' };

export const categoryLabel: Record<string, string> = {
  PUMP: 'Pompes',
  ELECTRONIC_BOARD: 'Cartes électroniques',
  MOTOR: 'Moteurs',
  SENSOR: 'Capteurs',
  ACCESSORY: 'Accessoires',
};
/** Format d'affichage des nombres et des dates (sans dépendance, utilisable par les services testés hors application). La devise et les montants ne changent jamais avec la langue. */
let tag = 'fr-FR';
export const setDisplayLocale = (value: string): void => { tag = value; };
export const displayLocale = (): string => tag;
/** Séparateur décimal d'un nombre déjà mis en texte avec un point : virgule en français, point en anglais. */
export const decimal = (text: string): string => (tag === 'fr-FR' ? text.replace('.', ',') : text);
