/**
 * Effets visuels WEB de l'identité ReLoop — isolés ici, avec leur solution de repli. Aucune bibliothèque : de la composition CSS statique.
 *
 *  - ThermalSurface : dégradé « thermique » (jade profond → menthe → ambre) réservé à l'accueil ; décor, jamais un indicateur de stock, de température ou d'alerte.
 *  - FlutedGlass    : verre strié (stries verticales légères, légère transparence, profondeur). Surface QUASI OPAQUE : texte et commandes restent sur un fond de contraste stable ;
 *                     sans `backdrop-filter`, en contraste forcé ou en réduction de transparence, la surface devient opaque.
 *  - Caustics       : reflets lumineux doux, STATIQUES, localisés dans un coin décoratif (jamais au-dessus de références, prix, tableaux, formulaires ou photos techniques).
 *  - BlueprintGrid  : trame technique discrète (plan industriel) ; aucun trait n'est une cote ni un dessin réel.
 * Aucun effet n'est animé : la préférence de réduction des mouvements n'a donc rien à supprimer ici ; les animations d'arrivée sont gérées par reanimated (`useReducedMotion`).
 */
import React, { useEffect } from 'react';
import { gradients, lightColors } from '@reloop/design-tokens';

const CSS = `
.rl-thermal{background:
  radial-gradient(70% 90% at 92% 100%, ${gradients.thermal[4]} 0%, rgba(242,169,59,0) 62%),
  radial-gradient(60% 80% at 74% 18%, ${gradients.thermal[3]} 0%, rgba(191,232,207,0) 66%),
  linear-gradient(105deg, ${gradients.thermal[0]} 0%, ${gradients.thermal[1]} 40%, ${gradients.thermal[2]} 78%, ${gradients.thermal[3]} 100%);}
.rl-fluted{position:relative;background-color:var(--rl-surface,#F7FBF8);
  background-image:repeating-linear-gradient(90deg, rgba(110,140,125,.16) 0 2px, rgba(255,255,255,0) 2px 12px);
  -webkit-backdrop-filter:blur(8px) saturate(1.05);backdrop-filter:blur(8px) saturate(1.05);
  border:1px solid rgba(255,255,255,.7);box-shadow:inset 0 1px 0 rgba(255,255,255,.6),0 22px 44px -28px rgba(8,46,35,.6);}
@supports (background-color:color-mix(in srgb, red, blue)){.rl-fluted{background-color:color-mix(in srgb, var(--rl-surface,#F7FBF8) 90%, transparent);}}
@supports not ((backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px))){.rl-fluted{background-color:var(--rl-surface,#F4FAF6);}}
@media (prefers-reduced-transparency: reduce){.rl-fluted{background-color:var(--rl-surface,#F4FAF6);-webkit-backdrop-filter:none;backdrop-filter:none;}}
@media (forced-colors: active){.rl-fluted{background:Canvas;border-color:CanvasText;box-shadow:none;}.rl-thermal{background:Canvas;}}
.rl-caustics{background:
  radial-gradient(40% 32% at 28% 30%, rgba(255,255,255,.34), rgba(255,255,255,0) 70%),
  radial-gradient(26% 40% at 62% 58%, rgba(255,255,255,.26), rgba(255,255,255,0) 72%),
  radial-gradient(34% 24% at 80% 22%, rgba(191,232,207,.40), rgba(191,232,207,0) 70%),
  radial-gradient(22% 30% at 40% 82%, rgba(255,255,255,.22), rgba(255,255,255,0) 72%);
  mix-blend-mode:soft-light;pointer-events:none;}
@media (forced-colors: active){.rl-caustics{display:none;}}
.rl-blueprint{background-color:var(--rl-bg,${lightColors.bg});
  background-image:
  linear-gradient(rgba(11,86,64,.13) 1px, transparent 1px), linear-gradient(90deg, rgba(11,86,64,.13) 1px, transparent 1px),
  linear-gradient(rgba(11,86,64,.07) 1px, transparent 1px), linear-gradient(90deg, rgba(11,86,64,.07) 1px, transparent 1px);
  background-size:120px 120px,120px 120px,24px 24px,24px 24px;}
[data-theme="dark"] .rl-blueprint{background-image:
  linear-gradient(rgba(127,224,181,.12) 1px, transparent 1px), linear-gradient(90deg, rgba(127,224,181,.12) 1px, transparent 1px),
  linear-gradient(rgba(127,224,181,.06) 1px, transparent 1px), linear-gradient(90deg, rgba(127,224,181,.06) 1px, transparent 1px);}
@media (forced-colors: active){.rl-blueprint{background-image:none;}}
`;

/** Injecte la feuille de style des effets une seule fois (idempotent). */
function useEffectStyles(): void {
  useEffect(() => {
    if (document.getElementById('rl-effects')) return;
    const el = document.createElement('style');
    el.id = 'rl-effects';
    el.textContent = CSS;
    document.head.appendChild(el);
  }, []);
}

/** Même modèle de mise en page qu'une View react-native (colonne flexible) : les enfants RN se placent comme ailleurs. */
const BASE: React.CSSProperties = { display: 'flex', flexDirection: 'column', minWidth: 0, boxSizing: 'border-box' };

type Box = { children?: React.ReactNode; style?: React.CSSProperties; testID?: string; label?: string };

export function ThermalSurface({ children, style, testID }: Box) {
  useEffectStyles();
  return <div className="rl-thermal" data-testid={testID} data-effect="thermal" style={{ ...BASE, position: 'relative', overflow: 'hidden', ...style }}>{children}</div>;
}

export function FlutedGlass({ children, style, testID }: Box) {
  useEffectStyles();
  return <div className="rl-fluted" data-testid={testID} data-effect="fluted-glass" style={{ ...BASE, ...style }}>{children}</div>;
}

/** Calque décoratif à poser DANS un conteneur positionné : ignoré par les technologies d'assistance. */
export function Caustics({ style, testID }: Omit<Box, 'children'>) {
  useEffectStyles();
  return <div className="rl-caustics" aria-hidden="true" data-testid={testID} data-effect="caustics" style={{ position: 'absolute', inset: 0, ...style }} />;
}

export function BlueprintGrid({ children, style, testID }: Box) {
  useEffectStyles();
  return <div className="rl-blueprint" data-testid={testID} data-effect="blueprint" style={{ ...BASE, ...style }}>{children}</div>;
}
