/**
 * Écran de connexion des deux applications : fond dégradé animé (halos qui dérivent lentement), carte qui apparaît en fondu, marque, bouton principal et BASCULE CLAIR / SOMBRE
 * (la connexion elle-même est hébergée par Keycloak : l'application ne voit jamais le mot de passe). Mouvement supprimé si l'utilisateur réduit les animations ; couleurs thématisées.
 * Mêmes `testID` que l'ancien `EmptyState` (« signin-gate », « signin-button ») : les parcours de test restent valides.
 */
import React from 'react';
import { View } from 'react-native';
import Animated, { Easing, FadeInDown, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withSequence, withTiming } from 'react-native-reanimated';
import { colors, motion, radii, shadows, spacing } from '@reloop/design-tokens';
import { Button, Text } from './index';
import { BrandMark } from './shell';
import { ThemeToggle } from './theme';

function Halo({ size, top, left, color, delay, drift }: { size: number; top: number | string; left: number | string; color: string; delay: number; drift: number }) {
  const reduce = useReducedMotion();
  const v = useSharedValue(0);
  React.useEffect(() => {
    if (reduce) return;
    v.value = withRepeat(withSequence(withTiming(1, { duration: 6000 + delay, easing: Easing.inOut(Easing.sin) }), withTiming(0, { duration: 6000 + delay, easing: Easing.inOut(Easing.sin) })), -1);
  }, [reduce, v, delay]);
  const style = useAnimatedStyle(() => ({ transform: [{ translateX: v.value * drift }, { translateY: v.value * -drift * 0.6 }, { scale: 1 + v.value * 0.06 }] }));
  return <Animated.View pointerEvents="none" style={[{ position: 'absolute', width: size, height: size, borderRadius: size / 2, top: top as never, left: left as never, backgroundColor: color, opacity: 0.55 }, style]} />;
}

export function SignInPanel({ title, hint, error, onSignIn, brand, buttonLabel = 'Se connecter', testID = 'signin-gate', buttonTestID = 'signin-button' }:
  { title: string; hint?: string; error?: string | null; onSignIn: () => void; brand: { name: string; tagline?: string }; buttonLabel?: string; testID?: string; buttonTestID?: string }) {
  const reduce = useReducedMotion();
  return (
    <View style={{ flex: 1, minHeight: 520, backgroundColor: colors.bg, overflow: 'hidden', alignItems: 'center', justifyContent: 'center', padding: spacing.lg }}>
      <Halo size={380} top={-120} left={-80} color={colors.accentSoft} delay={0} drift={40} />
      <Halo size={300} top="55%" left="62%" color={colors.secondarySoft} delay={1200} drift={-34} />
      <Halo size={180} top="12%" left="72%" color={colors.accentSoft} delay={600} drift={26} />
      <View style={{ position: 'absolute', top: spacing.lg, right: spacing.lg }}><ThemeToggle testID="signin-theme-toggle" labeled /></View>
      <Animated.View
        entering={reduce ? undefined : FadeInDown.duration(motion.slow).springify().damping(18)}
        testID={testID}
        style={[{ width: '100%', maxWidth: 440, gap: spacing.lg, padding: spacing.xl, borderRadius: radii.xl, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, alignItems: 'stretch' }, shadows.raised]}
      >
        <BrandMark name={brand.name} tagline={brand.tagline} />
        <View style={{ gap: spacing.sm }}>
          <Text variant="title" accessibilityRole="header">{title}</Text>
          {hint ? <Text muted>{hint}</Text> : null}
          {error ? <Text style={{ color: colors.ink, backgroundColor: colors.accentSoft, padding: spacing.sm, borderRadius: radii.sm }} accessibilityRole="alert">{error}</Text> : null}
        </View>
        <Button testID={buttonTestID} label={buttonLabel} onPress={onSignIn} />
      </Animated.View>
    </View>
  );
}
