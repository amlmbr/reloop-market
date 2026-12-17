/** Panier : quantités, signalement des produits indisponibles, des prix modifiés et du stock insuffisant ; le stock n'est pas réservé. */
import React from 'react';
import { ScrollView, View } from 'react-native';
import { router } from 'expo-router';
import { Badge, Button, Card, EmptyState, ProductPhoto, Screen, Text, formatMoney, useLang } from '@reloop/ui';
import { colors, radii, spacing } from '@reloop/design-tokens';
import { useAuth } from '@reloop/auth';
import { useCart } from '../contexte/CartProvider';
import { useQuote, useShopProductsByIds } from '../services/queries';
import { BoughtTogether } from '../components/Recommendations';

export default function CartScreen() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { lines, estimatedTotalCents, setQuantity, remove, ready } = useCart();
  const { status } = useAuth();
  const { byId, isGone } = useShopProductsByIds(lines.map((l) => l.productId));
  const quote = useQuote(lines).data;

  if (!ready) return <Screen><EmptyState title="Chargement du panier…" /></Screen>;
  if (lines.length === 0) {
    return <Screen><EmptyState testID="cart-empty" title="Votre panier est vide" hint="Ajoutez des références depuis le catalogue." action={<Button label="Parcourir le catalogue" onPress={() => router.dismissTo('/catalog')} />} /></Screen>;
  }

  // Vérifications d'affichage (le serveur revérifie tout à la commande) : produit devenu indisponible, prix modifié, stock insuffisant.
  const issues = lines.map((l) => {
    const p = byId.get(l.productId);
    const a = p?.availability;
    const unavailable = p ? p.status !== 'ACTIVE' || p.lifecycle !== 'PUBLISHED' : isGone(l.productId);
    const priceChanged = p && p.priceCents !== l.priceCents ? p.priceCents : null;
    const short = a && a.quantity_available < l.quantity ? a.quantity_available : null;
    return { unavailable, priceChanged, short };
  });
  const blocking = issues.some((x) => x.unavailable || x.short !== null);

  return (
    <ScrollView style={{ backgroundColor: colors.bg }}>
      <Screen testID="cart">
        {lines.map((l, i) => {
          const it = issues[i];
          const p = byId.get(l.productId);
          const priced = quote?.lines.find((q) => q.product_id === l.productId);
          const discounted = priced && priced.discount_percent > 0 ? priced : null;
          return (
            <Card key={l.productId} testID={`cart-line-${l.productId}`} style={{ gap: spacing.sm }}>
              <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center' }}>
                {p ? <View style={{ width: 72 }}><ProductPhoto image={p.images.find((im) => !im.isPlaceholder) ?? null} name={l.name} variant="thumb" /></View> : null}
                <View style={{ flex: 1, gap: spacing.xs }}>
                  <Text variant="heading">{l.name}</Text>
                  <Text variant="small" muted>{l.sku} · {formatMoney(l.priceCents)} l'unité</Text>
                </View>
              </View>
              {it.unavailable ? <Badge testID={`cart-unavailable-${l.productId}`} label="N'est plus commandable" tone="danger" /> : null}
              {it.priceChanged !== null ? <Badge testID={`cart-price-${l.productId}`} label={`Prix mis à jour : ${formatMoney(it.priceChanged)}`} tone="warning" /> : null}
              {discounted ? <Badge testID={`cart-discount-${l.productId}`} label={`−${discounted.discount_percent} % acheté avec ${lines.find((x) => x.productId === discounted.with_product_id)?.name ?? 'un achat récent'}`} tone="success" /> : null}
              {it.short !== null ? <Badge testID={`cart-short-${l.productId}`} label={`Stock insuffisant : ${it.short} disponible${it.short > 1 ? 's' : ''}`} tone="warning" /> : null}
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
                <Button testID={`cart-minus-${l.productId}`} label="−" accessibilityLabel={`Diminuer ${l.name}`} variant="secondary" onPress={() => setQuantity(l.productId, l.quantity - 1)} />
                <Text variant="heading" testID={`cart-qty-${l.productId}`}>{l.quantity}</Text>
                <Button testID={`cart-plus-${l.productId}`} label="+" accessibilityLabel={`Augmenter ${l.name}`} variant="secondary" onPress={() => setQuantity(l.productId, l.quantity + 1)} />
                {it.short !== null && it.short > 0 ? <Button label={`Ajuster à ${it.short}`} variant="ghost" onPress={() => setQuantity(l.productId, it.short!)} /> : null}
                <Button testID={`cart-remove-${l.productId}`} label="Retirer" variant="ghost" onPress={() => remove(l.productId)} />
                <View style={{ marginLeft: 'auto', alignItems: 'flex-end' }}>
                  {discounted ? <Text variant="small" muted style={{ textDecorationLine: 'line-through' }}>{formatMoney(discounted.list_unit_price_cents * l.quantity)}</Text> : null}
                  <Text variant="heading">{formatMoney(discounted ? discounted.line_total_cents : l.priceCents * l.quantity)}</Text>
                </View>
              </View>
            </Card>
          );
        })}
        <Card style={{ gap: spacing.sm }}>
          {quote && quote.discount_cents > 0 ? (
            <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
              <Text>Remise « acheté avec »</Text>
              <Text testID="cart-discount-total">−{formatMoney(quote.discount_cents)}</Text>
            </View>
          ) : null}
          <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
            <Text variant="heading">Total estimé</Text>
            <Text variant="heading" testID="cart-total" style={{ color: colors.accentStrong }}>{formatMoney(quote?.total_cents ?? estimatedTotalCents)}</Text>
          </View>
          <Text variant="caption" muted>Estimation : le prix et le stock sont revérifiés par le serveur à la commande, et le total définitif est calculé côté serveur. Le stock n'est pas réservé tant que vous n'avez pas confirmé la commande.</Text>
          {blocking ? <Text variant="small" style={{ color: '#7F1D1D' }}>Corrigez les lignes signalées pour pouvoir commander.</Text> : null}
          <Button testID="go-checkout" label={status === 'signedIn' ? 'Passer commande' : 'Se connecter pour commander'} disabled={blocking && status === 'signedIn'} onPress={() => router.push('/checkout')} />
        </Card>
        <BoughtTogether productIds={lines.map((l) => l.productId)} names={Object.fromEntries(lines.map((l) => [l.productId, l.name]))} />
      </Screen>
    </ScrollView>
  );
}
