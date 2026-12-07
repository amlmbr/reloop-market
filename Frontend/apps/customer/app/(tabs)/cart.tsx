/** Panier : quantités, signalement des produits indisponibles, des prix modifiés et du stock insuffisant ; le stock n'est pas réservé. */
import React from 'react';
import { ScrollView, View } from 'react-native';
import { router } from 'expo-router';
import { useQueries } from '@tanstack/react-query';
import { Badge, Button, Card, EmptyState, ProductPhoto, Screen, Text, formatMoney } from '@reloop/ui';
import { colors, radii, spacing } from '@reloop/design-tokens';
import { useApi } from '../../src/api';
import { useAuth } from '@reloop/auth';
import { useCart } from '../../src/cart/CartProvider';
import { useAvailability } from '../../src/queries';

export default function CartScreen() {
  const { lines, estimatedTotalCents, setQuantity, remove, ready } = useCart();
  const { status } = useAuth();
  const api = useApi();
  const products = useQueries({ queries: lines.map((l) => ({ queryKey: ['product', l.productId], queryFn: () => api.product(l.productId), enabled: status === 'signedIn', staleTime: 5_000 })) });
  const avail = useAvailability(lines.map((l) => l.productId));
  const byAvail = new Map((avail.data ?? []).map((a) => [a.product_id, a]));

  if (!ready) return <Screen><EmptyState title="Chargement du panier…" /></Screen>;
  if (lines.length === 0) {
    return <Screen><EmptyState testID="cart-empty" title="Votre panier est vide" hint="Ajoutez des références depuis le catalogue." action={<Button label="Parcourir le catalogue" onPress={() => router.dismissTo('/catalog')} />} /></Screen>;
  }

  // Vérifications d'affichage (le serveur revérifie tout à la commande) : produit devenu indisponible, prix modifié, stock insuffisant.
  const issues = lines.map((l, i) => {
    const p = products[i]?.data;
    const loaded = products[i]?.isSuccess;
    const a = byAvail.get(l.productId);
    const unavailable = loaded && (!p || p.status !== 'ACTIVE' || p.lifecycle !== 'PUBLISHED');
    const priceChanged = loaded && p && p.priceCents !== l.priceCents ? p.priceCents : null;
    const short = a && a.quantity_available < l.quantity ? a.quantity_available : null;
    return { unavailable, priceChanged, short };
  });
  const blocking = issues.some((x) => x.unavailable || x.short !== null);

  return (
    <ScrollView style={{ backgroundColor: colors.bg }}>
      <Screen testID="cart">
        {lines.map((l, i) => {
          const it = issues[i];
          return (
            <Card key={l.productId} testID={`cart-line-${l.productId}`} style={{ gap: spacing.sm }}>
              <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center' }}>
                {products[i]?.data ? <View style={{ width: 72 }}><ProductPhoto image={products[i].data!.images.find((im) => !im.isPlaceholder) ?? null} name={l.name} variant="thumb" /></View> : null}
                <View style={{ flex: 1, gap: spacing.xs }}>
                  <Text variant="heading">{l.name}</Text>
                  <Text variant="small" muted>{l.sku} · {formatMoney(l.priceCents)} l'unité</Text>
                </View>
              </View>
              {it.unavailable ? <Badge testID={`cart-unavailable-${l.productId}`} label="N'est plus commandable" tone="danger" /> : null}
              {it.priceChanged !== null ? <Badge testID={`cart-price-${l.productId}`} label={`Prix mis à jour : ${formatMoney(it.priceChanged)}`} tone="warning" /> : null}
              {it.short !== null ? <Badge testID={`cart-short-${l.productId}`} label={`Stock insuffisant : ${it.short} disponible${it.short > 1 ? 's' : ''}`} tone="warning" /> : null}
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
                <Button testID={`cart-minus-${l.productId}`} label="−" accessibilityLabel={`Diminuer ${l.name}`} variant="secondary" onPress={() => setQuantity(l.productId, l.quantity - 1)} />
                <Text variant="heading" testID={`cart-qty-${l.productId}`}>{l.quantity}</Text>
                <Button testID={`cart-plus-${l.productId}`} label="+" accessibilityLabel={`Augmenter ${l.name}`} variant="secondary" onPress={() => setQuantity(l.productId, l.quantity + 1)} />
                {it.short !== null && it.short > 0 ? <Button label={`Ajuster à ${it.short}`} variant="ghost" onPress={() => setQuantity(l.productId, it.short!)} /> : null}
                <Button testID={`cart-remove-${l.productId}`} label="Retirer" variant="ghost" onPress={() => remove(l.productId)} />
                <Text variant="heading" style={{ marginLeft: 'auto' }}>{formatMoney(l.priceCents * l.quantity)}</Text>
              </View>
            </Card>
          );
        })}
        <Card style={{ gap: spacing.sm }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
            <Text variant="heading">Total estimé</Text>
            <Text variant="heading" testID="cart-total" style={{ color: colors.accentStrong }}>{formatMoney(estimatedTotalCents)}</Text>
          </View>
          <Text variant="caption" muted>Estimation : le prix et le stock sont revérifiés par le serveur à la commande, et le total définitif est calculé côté serveur. Le stock n'est pas réservé tant que vous n'avez pas confirmé la commande.</Text>
          {blocking ? <Text variant="small" style={{ color: '#7F1D1D' }}>Corrigez les lignes signalées pour pouvoir commander.</Text> : null}
          <Button testID="go-checkout" label={status === 'signedIn' ? 'Passer commande' : 'Se connecter pour commander'} disabled={blocking && status === 'signedIn'} onPress={() => router.push('/checkout')} />
        </Card>
      </Screen>
    </ScrollView>
  );
}
