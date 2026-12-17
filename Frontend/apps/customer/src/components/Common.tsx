/** Composants de la boutique : invitation à se connecter, image indicative, disponibilité, ajout au panier avec retour, libellés d'attributs. */
import React, { useCallback, useState } from 'react';
import { View } from 'react-native';
import Animated, { useAnimatedStyle, useReducedMotion, useSharedValue, withSequence, withTiming } from 'react-native-reanimated';
import { router } from 'expo-router';
import { Badge, Button, EmptyState, Notice, SignInPanel, Text, ProductPhoto } from '@reloop/ui';
import { categoryLabel, colors, motion, radii, spacing } from '@reloop/design-tokens';
import type { Availability, Product } from '@reloop/shared-types';
import { useAuth } from '@reloop/auth';
import { useCart } from '../contexte/CartProvider';

/** Les pages du catalogue exigent une session : sans jeton l'API répond 401, on invite donc à se connecter. */
export function SignInGate({ what }: { what: string }) {
  const { status, signIn, error } = useAuth();
  if (status === 'loading') return <EmptyState testID="auth-loading" title="Chargement de votre session…" />;
  return (
    <SignInPanel
      title="Connexion requise"
      brand={{ name: 'ReLoop Market', tagline: 'Boutique et réparations' }}
      hint={`${what} Connectez-vous avec votre compte ReLoop. La page de connexion est hébergée par Keycloak : l'application ne voit jamais votre mot de passe.`}
      error={error ?? null}
      onSignIn={() => void signIn()}
    />
  );
}

/** Vignette d'un produit : photographie (libellée si elle illustre une famille) ou « Photo indisponible » ; jamais une illustration dessinée ni l'image d'une autre référence. */
export function ProductImage({ product, size = 96 }: { product: Pick<Product, 'category' | 'images' | 'name'>; size?: number }) {
  return (
    <View style={{ width: size }}>
      <ProductPhoto image={product.images.find((i) => !i.isPlaceholder) ?? null} name={product.name} variant="thumb" />
    </View>
  );
}

/** undefined = lecture en cours ; null = le Stock n'a pas répondu (jamais présenté comme une rupture). */
export function AvailabilityBadge({ availability, testPrefix = 'availability' }: { availability?: Availability | null; testPrefix?: string }) {
  const { status } = useAuth();
  if (status === 'signedOut') return <Badge testID={`${testPrefix}-guest`} label="Disponibilité après connexion" tone="neutral" />;   // le stock ne se lit qu'avec un compte
  if (availability === null) return <Badge testID={`${testPrefix}-unknown`} label="Disponibilité inconnue" tone="warning" />;
  if (!availability) return <Badge label="Disponibilité…" tone="neutral" />;
  if (availability.status === 'OUT_OF_STOCK') return <Badge testID={`${testPrefix}-out`} label="Rupture de stock" tone="danger" />;
  if (availability.status === 'LOW') return <Badge testID={`${testPrefix}-low`} label={`Stock faible : ${availability.quantity_available} restant${availability.quantity_available > 1 ? 's' : ''}`} tone="warning" />;
  return <Badge testID={`${testPrefix}-in`} label="En stock" tone="success" />;
}

/**
 * Ajout au panier avec retour visuel : le bouton « pulse » et un message apparaît en fondu. Les animations sont SUPPRIMÉES si
 * l'utilisateur réduit les animations, ne bloquent jamais l'action et ne cachent aucun état.
 */
export function AddToCart({ product, quantity, disabled, onAdded, showNotice = true }: { product: Product; quantity: number; disabled?: boolean; onAdded?: (n: number) => void; showNotice?: boolean }) {
  const { add } = useCart();
  const reduce = useReducedMotion();
  const scale = useSharedValue(1);
  const [done, setDone] = useState<number | null>(null);
  const style = useAnimatedStyle(() => ({ transform: [{ scale: scale.value }] }));
  const onPress = useCallback(() => {
    add({ productId: product.productId, sku: product.sku, name: product.name, priceCents: product.priceCents }, quantity);
    if (!reduce) scale.value = withSequence(withTiming(1.05, { duration: motion.fast }), withTiming(1, { duration: motion.normal }));
    setDone(quantity);
    onAdded?.(quantity);
    setTimeout(() => setDone(null), 8000);
  }, [add, product, quantity, reduce, scale, onAdded]);
  return (
    <View style={{ gap: spacing.sm }}>
      <Animated.View style={style}>
        <Button testID="add-to-cart" label="Ajouter au panier" onPress={onPress} disabled={disabled} />
      </Animated.View>
      {done !== null && showNotice ? <AddedNotice count={done} name={product.name} /> : null}
    </View>
  );
}

/** Retour d'ajout au panier : n'apparaît qu'APRÈS l'ajout effectif (le panier est local, il n'y a pas de réponse serveur à attendre) ; ajouter ne réserve pas le stock. */
export function AddedNotice({ count, name }: { count: number; name: string }) {
  return (
    <Notice testID="added-notice" tone="success">
      <View style={{ gap: spacing.sm }}>
        <Text style={{ color: '#14532D' }}>{`${count} × ${name} ajouté au panier.`}</Text>
        <Button testID="go-to-cart" label="Voir le panier" variant="secondary" onPress={() => router.dismissTo('/cart')} />
      </View>
    </Notice>
  );
}

export const conditionLabel: Record<string, string> = { REFURBISHED: 'Reconditionnée', REUSED_TESTED: 'Réemploi testé', NEW_SURPLUS: 'Neuve (surplus)' };

const attributeLabels: Record<string, string> = {
  voltage: 'Tension (V)', flow_rate: 'Débit (L/h)', pressure: 'Pression', dimensions: 'Dimensions', manufacturer_reference: 'Référence fabricant',
  connectors: 'Connecteurs', revision: 'Révision', power_w: 'Puissance (W)', rotation_speed_rpm: 'Vitesse (tr/min)', measurement_type: 'Type de mesure',
  range: 'Plage', power_supply: 'Alimentation', accessory_type: "Type d'accessoire",
};
export function humanAttribute(key: string, value: unknown): [string, string] {
  const label = attributeLabels[key] ?? key;
  if (value === null || value === undefined || value === '') return [label, 'Non renseigné'];
  if (key === 'pressure') return [label, `${String(value)} (unité non confirmée)`];   // aucune source ne fixe l'unité
  if (value && typeof value === 'object' && !Array.isArray(value)) return [label, Object.entries(value as Record<string, unknown>).map(([k, v]) => `${k.replace('_mm', '')} ${v} mm`).join(' × ')];
  return [label, Array.isArray(value) ? value.join(', ') : String(value)];
}
