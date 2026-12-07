/**
 * Effets visuels — version NATIVE (iOS / Android) : AUCUN effet (dégradé thermique, verre strié, reflets, trame) n'est implémenté hors du web ; chaque composant devient une
 * surface UNIE et opaque (jade foncé, ivoire ou blanc) qui garde le même contraste. Les effets web sont dans effects.web.tsx.
 */
import React from 'react';
import { View, type ViewStyle } from 'react-native';
import { colors, gradients } from '@reloop/design-tokens';

type Box = { children?: React.ReactNode; style?: ViewStyle | ViewStyle[]; testID?: string; label?: string };

export const ThermalSurface = ({ children, style, testID }: Box) => <View testID={testID} style={[{ backgroundColor: gradients.thermal[1], overflow: 'hidden' }, style as ViewStyle]}>{children}</View>;
export const FlutedGlass = ({ children, style, testID }: Box) => <View testID={testID} style={[{ backgroundColor: colors.surface }, style as ViewStyle]}>{children}</View>;
export const Caustics = (_: Omit<Box, 'children'>) => null;
export const BlueprintGrid = ({ children, style, testID }: Box) => <View testID={testID} style={[{ backgroundColor: colors.bg }, style as ViewStyle]}>{children}</View>;
