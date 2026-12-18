/** Fiche produit : galerie, prix, disponibilité, caractéristiques, compatibilités validées, références compatibles, ajout au panier. */
import React, { useState } from 'react';
import { View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Screen, Text, formatDateTime, formatMoney, useBreakpoint, useLang } from '@reloop/ui';
import { colors, spacing } from '@reloop/design-tokens';
import { useReferentials } from '../services/referentials';
import { AddToCart, AddedNotice, AvailabilityBadge, conditionLabel, humanAttribute } from '../components/Common';
import { FavoriteButton, ProductCard, ProductGallery, STICKY_BAR_SPACE, StickyPurchaseBar } from '../components/CatalogUi';
import { useAuth } from '@reloop/auth';
import { useShopProduct } from '../services/queries';
import { AskAssistantButton } from '../components/AssistantPanel';
import { BoughtTogether } from '../components/Recommendations';
import { RepairersBlock } from '../components/RepairersBlock';

export default function ProductPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { id, qty } = useLocalSearchParams<{ id: string; qty?: string }>();
  const productId = Number(id);
  const { status, signIn } = useAuth();
  const guest = status === 'signedOut';
  const bp = useBreakpoint();
  const { categoryName, sectorName } = useReferentials();
  const q = useShopProduct(productId);
  const [quantity, setQuantity] = useState(() => { const n = Number(qty); return Number.isInteger(n) && n >= 1 && n <= 99 ? n : 1; });   // quantité préremplie par l'assistant : le client confirme lui-même l'ajout
  const [added, setAdded] = useState<number | null>(null);

  if (q.isLoading) return <Screen><LoadingList rows={2} /></Screen>;
  if (q.isError) return <Screen><ErrorState testID="product-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} /></Screen>;
  const p = q.data;
  if (!p) return <Screen><EmptyState testID="product-missing" title="Référence introuvable" hint="Elle n'existe pas ou n'est plus commandable." /></Screen>;

  const a = p.availability;
  const related = p.compatibleProducts ?? [];
  const outOfStock = a?.status === 'OUT_OF_STOCK';
  const max = a ? Math.max(1, a.quantity_available) : 100;
  const phone = bp === 'phone';
  const price = formatMoney(p.priceCents, p.currency);

  const quantityRow = (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md }}>
      <Text variant="small">Quantité</Text>
      <Button testID="qty-minus" label="−" accessibilityLabel="Diminuer la quantité" variant="secondary" disabled={quantity <= 1} onPress={() => setQuantity((n) => Math.max(1, n - 1))} />
      <Text variant="heading" testID="qty-value" accessibilityLiveRegion="polite" style={{ minWidth: 28, textAlign: 'center', fontVariant: ['tabular-nums'] }}>{quantity}</Text>
      <Button testID="qty-plus" label="+" accessibilityLabel="Augmenter la quantité" variant="secondary" disabled={quantity >= max} onPress={() => setQuantity((n) => Math.min(max, n + 1))} />
    </View>
  );

  const info = (
    <View style={{ flex: 1, minWidth: 0, gap: spacing.md }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: spacing.md }}>
        <View style={{ flex: 1, gap: spacing.xs }}>
          <Text variant="caption" style={{ color: colors.secondaryStrong, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6 }}>{categoryName(p.category)}</Text>
          <Text variant="title" testID="product-name">{p.name}</Text>
          <Text muted>Référence {p.sku}</Text>
          <AskAssistantButton testID="ask-assistant-product" prompt={`La référence ${p.sku} est-elle compatible avec mon équipement ? Quelle est sa disponibilité ?`} context={`${p.name} (${p.sku})`} />
        </View>
        <FavoriteButton product={p} />
      </View>
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        {p.condition ? <Badge label={conditionLabel[p.condition] ?? p.condition} tone="info" /> : null}
        <AvailabilityBadge availability={a} />
        {p.isSynthetic ? <Badge testID="product-demo" label="Donnée de démonstration" tone="neutral" /> : null}
      </View>
      <Text variant="display" style={{ color: colors.accentStrong, fontVariant: ['tabular-nums'] }} testID="product-price">{price}</Text>
      <Text variant="caption" muted>Prix hors frais de livraison. Le total définitif est calculé par le serveur à la commande ; ajouter au panier ne réserve pas le stock.</Text>
      {quantityRow}
      {phone ? null : <AddToCart product={p} quantity={quantity} disabled={outOfStock} />}
      {guest ? (
        <View testID="product-guest" style={{ gap: spacing.xs }}>
          <Text variant="small" muted>La disponibilité, la commande et le suivi demandent un compte. Votre panier est conservé sur cet appareil.</Text>
          <Button testID="product-signin" label="Se connecter" variant="secondary" onPress={() => void signIn(`/product/${p.productId}`)} />
        </View>
      ) : null}
      {outOfStock ? <Text variant="small" style={{ color: '#7F1D1D' }}>Cette référence est en rupture : elle ne peut pas être ajoutée au panier.</Text> : null}
      {guest ? null : <Button testID="product-repair" label="Préparer une demande de réparation" variant="secondary" accessibilityLabel={`Préparer une demande de réparation pour ${p.name}`} onPress={() => router.push('/repairs')} />}
    </View>
  );

  return (
    <View style={{ flex: 1 }}>
      <Screen testID="product" scroll bottomSpace={phone ? STICKY_BAR_SPACE : 0}>
        <View style={{ flexDirection: bp === 'phone' ? 'column' : 'row', gap: spacing.xl, alignItems: 'flex-start' }}>
          <View style={{ width: bp === 'phone' ? '100%' : '48%', maxWidth: bp === 'phone' ? undefined : 520 }}><ProductGallery product={p} /></View>
          {info}
        </View>

        {p.description ? <Card><Text variant="heading">Description</Text><Text>{p.description}</Text></Card> : null}

        <View style={{ flexDirection: bp === 'desktop' ? 'row' : 'column', gap: spacing.lg, alignItems: 'stretch' }}>
          <Card testID="product-identity" style={{ gap: spacing.sm, flex: 1 }}>
            <Text variant="heading">Identité de la référence</Text>
            {([['Secteur', sectorName(p.sector)], ["Famille d'équipement", p.equipmentFamily], ['Marque', p.brand], ['Référence fabricant', p.manufacturerRef]] as const).map(([label, value]) => (
              <View key={label} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.lg }}><Text muted>{label}</Text><Text style={{ flexShrink: 1, textAlign: 'right' }}>{value ?? 'Non renseigné'}</Text></View>
            ))}
            <Text variant="caption" muted>Cette fiche décrit la RÉFÉRENCE. L'exemplaire livré est contrôlé et noté (grade A, B ou C) avant d'être proposé ; son numéro de série, sa provenance et son contrôle sont suivis par le service Stock et visibles du personnel, pas de l'acheteur.</Text>
          </Card>

          <Card testID="product-attributes" style={{ gap: spacing.sm, flex: 1 }}>
            <Text variant="heading">Caractéristiques</Text>
            {Object.entries(p.attributes).map(([k, v]) => {
              const [label, value] = humanAttribute(k, v);
              return <View key={k} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.lg }}><Text muted>{label}</Text><Text style={{ flexShrink: 1, textAlign: 'right' }}>{value}</Text></View>;
            })}
          </Card>

          <Card testID="product-compat" style={{ gap: spacing.sm, flex: 1 }}>
            <Text variant="heading">Compatibilité</Text>
            {p.compatibility.length === 0 ? <Text muted>Aucune compatibilité documentée pour cette référence.</Text> : p.compatibility.map((c) => (
              <View key={c.equipmentModel} style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md }}>
                <View style={{ flexShrink: 1 }}>
                  <Text>{c.equipmentModel}</Text>
                  <Text variant="caption" muted>{c.verifiedAt ? `Vérifiée le ${formatDateTime(c.verifiedAt)}` : 'Date de vérification non renseignée'} · source : {c.source ?? 'non renseignée'}</Text>
                </View>
                <Badge label={c.validated ? 'Validée' : 'Non validée'} tone={c.validated ? 'success' : 'warning'} />
              </View>
            ))}
            <Text variant="caption" muted>Seules les compatibilités « Validées » sont garanties ; les autres sont données à titre indicatif.</Text>
          </Card>
        </View>

        <RepairersBlock product={p} />

        {outOfStock ? null : <BoughtTogether productIds={[p.productId]} names={{ [p.productId]: p.name }} main={{ productId: p.productId, sku: p.sku, name: p.name, priceCents: p.priceCents }} />}

        {related.length > 0 ? (
          <View testID="product-related" style={{ gap: spacing.md }}>
            <Text variant="heading" accessibilityRole="header">Pièces pour les mêmes équipements</Text>
            <Text variant="caption" muted>Autres références publiées partageant au moins un modèle d'équipement validé avec celle-ci.</Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg }}>
              {related.map((r) => (
                <View key={r.productId} style={{ width: bp === 'phone' ? '100%' : bp === 'tablet' ? '48.5%' : '31.5%' }}>
                  <ProductCard product={r} availability={r.availability} stockTestPrefix="related-availability" />
                </View>
              ))}
            </View>
          </View>
        ) : null}
      </Screen>
      <StickyPurchaseBar price={price} notice={added !== null ? <AddedNotice count={added} name={p.name} /> : undefined}>
        <AddToCart product={p} quantity={quantity} disabled={outOfStock} showNotice={false} onAdded={(n) => { setAdded(n); setTimeout(() => setAdded(null), 8000); }} />
      </StickyPurchaseBar>
    </View>
  );
}
