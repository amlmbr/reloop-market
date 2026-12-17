/**
 * Boîte de dialogue / feuille modale accessible. S'appuie sur `Modal` : sur le web, react-native-web piège le focus dans la boîte, l'arrière-plan devient
 * inerte et Échap appelle `onRequestClose` ; sur Android, le retour système appelle la même fonction (la boîte se ferme avant toute navigation).
 * Fermeture aussi par le bouton « Fermer » et le clic sur le fond. Animation : glissement + fond atténué (supprimés si l'utilisateur réduit les animations).
 */
import React, { useEffect, useState } from 'react';
import { Modal, Pressable, View, useWindowDimensions } from 'react-native';
import Animated, { Easing, useAnimatedStyle, useReducedMotion, useSharedValue, withTiming } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { borders, colors, layout, motion, radii, spacing, zIndex } from '@reloop/design-tokens';
import { Text } from './index';
import { t } from './i18n';

export function AccessibleDialog({ visible, onClose, title, children, testID, footer, accent }: { visible: boolean; onClose: () => void; title: string; children: React.ReactNode; testID?: string; footer?: React.ReactNode; accent?: string }) {
  const reduce = useReducedMotion();
  const p = useSharedValue(0);
  const [mounted, setMounted] = useState(visible);
  const { height, width } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const sheet = width < 768;

  useEffect(() => {
    if (visible) {
      setMounted(true);
      p.value = withTiming(1, { duration: reduce ? motion.reduced : motion.drawer, easing: Easing.bezier(...(motion.easing.emphasized as [number, number, number, number])) });
      return undefined;
    }
    p.value = withTiming(0, { duration: reduce ? motion.reduced : motion.drawer - 60 });
    const t = setTimeout(() => setMounted(false), reduce ? 0 : motion.drawer);
    return () => clearTimeout(t);
  }, [visible]); // eslint-disable-line react-hooks/exhaustive-deps

  const scrim = useAnimatedStyle(() => ({ opacity: p.value }));
  const panel = useAnimatedStyle(() => ({ opacity: sheet ? 1 : p.value, transform: [{ translateY: (1 - p.value) * (sheet ? height * 0.4 : 24) }] }));
  if (!mounted) return null;
  return (
    <Modal transparent visible animationType="none" onRequestClose={onClose} statusBarTranslucent>
      <View style={{ flex: 1, justifyContent: sheet ? 'flex-end' : 'center', alignItems: 'center', zIndex: zIndex.sheet }}>
        <Animated.View style={[{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, backgroundColor: colors.overlay }, scrim]}>
          <Pressable testID={testID ? `${testID}-scrim` : undefined} accessibilityRole="button" accessibilityLabel={t('Fermer')} onPress={onClose} style={{ flex: 1 }} />
        </Animated.View>
        <Animated.View testID={testID} accessibilityViewIsModal accessibilityLabel={t(title)}
          style={[{ width: '100%', maxWidth: sheet ? undefined : 520, maxHeight: height * 0.88, backgroundColor: colors.surface, borderWidth: borders.strong, borderColor: colors.borderStrong, borderTopLeftRadius: radii.xl, borderTopRightRadius: radii.xl, borderBottomLeftRadius: sheet ? 0 : radii.xl, borderBottomRightRadius: sheet ? 0 : radii.xl, padding: spacing.lg, paddingBottom: Math.max(insets.bottom, spacing.lg), gap: spacing.md }, panel]}>
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.md }}>
            <Text variant="heading" accessibilityRole="header">{title}</Text>
            <Pressable testID={testID ? `${testID}-close` : undefined} accessibilityRole="button" accessibilityLabel={t('Fermer')} onPress={onClose} style={{ minHeight: layout.touchTarget, minWidth: layout.touchTarget, alignItems: 'center', justifyContent: 'center' }}>
              <Text style={{ fontWeight: '700', color: accent ?? colors.accentStrong }}>Fermer</Text>
            </Pressable>
          </View>
          <View style={{ gap: spacing.md, flexShrink: 1 }}>{children}</View>
          {footer}
        </Animated.View>
      </View>
    </Modal>
  );
}
