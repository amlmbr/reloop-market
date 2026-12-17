/** Composants du catalogue : carte produit, bouton favori, filtres, galerie, barre d'achat fixe (téléphone). */
import React, { useState } from 'react';
import { Linking, Pressable, View } from 'react-native';
import Animated, { useAnimatedStyle, useReducedMotion, useSharedValue, withSequence, withTiming } from 'react-native-reanimated';
import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import { AccessibleDialog, Badge, Button, Card, ProductPhoto, Text, formatMoney, representationLabel, useBreakpoint, t } from '@reloop/ui';
import { borders, colors, iconSizes, layout, motion, radii, shadows, spacing, zIndex } from '@reloop/design-tokens';
import { useReferentials } from '../services/referentials';
import type { Availability, Category, Product, ProductImage, ProductSort, Sector } from '@reloop/shared-types';
import { useFavorites } from '../contexte/FavoritesProvider';
import { AvailabilityBadge, conditionLabel } from './Common';

export const productSeed = (name: string) => Array.from(name).reduce((n, ch) => (n * 31 + ch.charCodeAt(0)) % 9973, 7);

// ---- favoris -------------------------------------------------------------------------------------------------------------
/** Bouton favori : l'état change (cœur plein + libellé accessible) et le cœur « bat » 180 ms ; l'écriture locale est immédiate, il n'y a pas d'appel serveur à attendre. */
export function FavoriteButton({ product, size = layout.touchTarget }: { product: Pick<Product, 'productId' | 'name'>; size?: number }) {
  const { has, toggle } = useFavorites();
  const reduce = useReducedMotion();
  const on = has(product.productId);
  const s = useSharedValue(1);
  const a = useAnimatedStyle(() => ({ transform: [{ scale: s.value }] }));
  const press = () => {
    toggle(product.productId);
    if (!reduce) s.value = withSequence(withTiming(1.3, { duration: motion.favorite / 2 }), withTiming(1, { duration: motion.favorite }));
  };
  return (
    <Pressable testID={`fav-${product.productId}`} accessibilityRole="button" accessibilityLabel={t(on ? `Retirer ${product.name} des favoris` : `Ajouter ${product.name} aux favoris`)}
      accessibilityState={{ selected: on }} onPress={press} hitSlop={4}
      style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: colors.surface, borderWidth: borders.strong, borderColor: colors.borderStrong, alignItems: 'center', justifyContent: 'center' }}>
      <Animated.View style={a}>
        <Ionicons name={on ? 'heart' : 'heart-outline'} size={iconSizes.lg - 2} color={on ? '#B91C1C' : colors.ink} />
      </Animated.View>
    </Pressable>
  );
}

// ---- carte produit ---------------------------------------------------------------------------------------------------------
/**
 * Le bouton favori est un FRÈRE de la carte (pas son enfant) : un clic sur le cœur n'ouvre jamais la fiche.
 * Photo au cadre 4:3 (objet jamais recadré), libellée « Photo illustrative » quand elle montre une famille de pièces et non la référence vendue ;
 * sans photographie autorisée : « Photo indisponible » (jamais l'image d'une autre référence).
 */
export function ProductCard({ product: p, availability, eager = false, stockTestPrefix }: { product: Product; availability?: Availability | null; eager?: boolean; imageHeight?: number; stockTestPrefix?: string }) {
  const { categoryName, sectorName } = useReferentials();
  const photo = p.images.find((i) => !i.isPlaceholder) ?? null;
  return (
    <View style={{ position: 'relative' }}>
      <Card testID={`product-${p.productId}`} accessibilityLabel={t(`${p.name}, ${formatMoney(p.priceCents, p.currency)}`)} onPress={() => router.push(`/product/${p.productId}`)} style={{ padding: 0, overflow: 'hidden' }}>
        <ProductPhoto image={photo} name={p.name} variant="card" eager={eager} testID={`product-photo-${p.productId}`} />
        <View style={{ padding: spacing.md, gap: spacing.xs }}>
          <Text variant="caption" style={{ color: colors.secondaryStrong, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6 }}>{categoryName(p.category)}</Text>
          <Text variant="heading" numberOfLines={2}>{p.name}</Text>
          <Text variant="small" muted>Réf. {p.sku}{p.brand ? ` · ${p.brand}` : ''}</Text>
          {p.sector ? <Text variant="caption" muted testID={`product-sector-${p.productId}`}>{sectorName(p.sector)}</Text> : null}
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.sm, flexWrap: 'wrap' }}>
            <Text variant="heading" testID={`product-price-${p.productId}`} style={{ color: colors.accentStrong, fontVariant: ['tabular-nums'] }}>{formatMoney(p.priceCents, p.currency)}</Text>
            {p.condition ? <Badge label={conditionLabel[p.condition] ?? p.condition} tone="info" /> : null}
          </View>
          <AvailabilityBadge availability={availability} testPrefix={stockTestPrefix} />
        </View>
      </Card>
      <View style={{ position: 'absolute', top: spacing.sm, right: spacing.sm, zIndex: zIndex.sticky }}><FavoriteButton product={p} /></View>
    </View>
  );
}

// ---- filtres ---------------------------------------------------------------------------------------------------------------------
export const SORTS: { key: ProductSort; label: string }[] = [
  { key: 'NAME_ASC', label: 'Nom A→Z' }, { key: 'SKU_ASC', label: 'Référence A→Z' }, { key: 'PRICE_ASC', label: 'Prix croissant' }, { key: 'PRICE_DESC', label: 'Prix décroissant' }, { key: 'UPDATED_DESC', label: 'Récents' },
];

/** Option de filtre : ligne plate (sans ombre décalée : réservée aux boutons d'action) ; l'option choisie est marquée par un fond, un contour net ET une coche. */
function FilterOption({ label, selected, onPress, testID }: { label: string; selected: boolean; onPress: () => void; testID: string }) {
  return (
    <Pressable testID={testID} accessibilityRole="radio" aria-checked={selected} accessibilityLabel={t(label)} accessibilityState={{ selected, checked: selected }} onPress={onPress}
      style={({ pressed }) => ({ minHeight: layout.touchTarget, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.sm, paddingHorizontal: spacing.md, borderRadius: radii.md, borderWidth: borders.strong,
        borderColor: selected ? colors.borderStrong : colors.border, backgroundColor: selected ? colors.accentSoft : colors.surface, opacity: pressed ? 0.85 : 1 })}>
      <Text style={{ fontWeight: selected ? '700' : '500', color: selected ? colors.accentStrong : colors.ink }}>{label}</Text>
      {selected ? <Ionicons name="checkmark" size={iconSizes.md} color={colors.accentStrong} /> : null}
    </Pressable>
  );
}

/** Même contenu en panneau latéral (bureau) et dans la feuille modale (tablette / téléphone). Les filtres sont exécutés par l'API. */
export function ProductFilters({ category, sector, sort, onCategory, onSector, onSort, onReset, active }: { category?: Category; sector?: Sector; sort: ProductSort; onCategory: (c?: Category) => void; onSector: (s?: Sector) => void; onSort: (s: ProductSort) => void; onReset: () => void; active: number }) {
  const { categories, sectorsWithProducts } = useReferentials();
  return (
    <View style={{ gap: spacing.lg }}>
      <View style={{ gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par catégorie')}>
        <Text variant="small" style={{ fontWeight: '700' }}>Catégorie</Text>
        <FilterOption testID="cat-all" label="Toutes" selected={!category} onPress={() => onCategory(undefined)} />
        {categories.map((c) => (
          <FilterOption key={c.code} testID={`cat-${c.code}`} label={c.label} selected={category === c.code} onPress={() => onCategory(c.code)} />
        ))}
      </View>
      <View style={{ gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par secteur')}>
        <Text variant="small" style={{ fontWeight: '700' }}>Secteur</Text>
        <FilterOption testID="sector-all" label="Tous secteurs" selected={!sector} onPress={() => onSector(undefined)} />
        {sectorsWithProducts.map((s) => (
          <FilterOption key={s.code} testID={`sector-${s.code}`} label={s.label} selected={sector === s.code} onPress={() => onSector(s.code)} />
        ))}
      </View>
      <View style={{ gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Trier')}>
        <Text variant="small" style={{ fontWeight: '700' }}>Trier par</Text>
        {SORTS.map((s) => <FilterOption key={s.key} testID={`sort-${s.key}`} label={s.label} selected={sort === s.key} onPress={() => onSort(s.key)} />)}
      </View>
      <Button testID="filters-reset" label={active > 0 ? `Réinitialiser (${active})` : 'Réinitialiser'} variant="secondary" disabled={active === 0} onPress={onReset} />
    </View>
  );
}

// ---- galerie ---------------------------------------------------------------------------------------------------------------------
/** Ligne de provenance d'une photo : crédit, licence, lien vers la page d'origine ; toujours affichée avec la photo. */
function PhotoCredit({ image }: { image: ProductImage }) {
  const label = representationLabel(image);
  return (
    <View testID="photo-credit" style={{ gap: 2 }}>
      <Text variant="small" style={{ fontWeight: '700' }}>{label?.short}{image.representation === 'family' ? ' — famille de pièces' : ''}</Text>
      <Text variant="caption" muted>{label?.long}</Text>
      {image.representation !== 'model' && image.representation !== 'instance' ? <Text variant="caption" muted testID="photo-exact-unavailable">Photo du modèle exact indisponible : aucune photographie autorisée de cette référence n'est enregistrée.</Text> : null}
      {image.credit ? <Text variant="caption" muted>Crédit : {image.credit}</Text> : null}
      {image.source ? (
        <Pressable accessibilityRole="link" accessibilityLabel={t("Ouvrir la page d'origine de la photo (nouvelle fenêtre)")} onPress={() => void Linking.openURL(image.source!)} style={{ minHeight: 24, justifyContent: 'center', alignSelf: 'flex-start' }}>
          <Text variant="caption" style={{ color: colors.accentStrong, textDecorationLine: 'underline' }}>Page d'origine et licence</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

/**
 * Galerie de la fiche : photographies de la référence (jamais d'illustration dessinée), ratio natif conservé, zoom accessible (fenêtre de dialogue : focus piégé,
 * Échap et bouton « Fermer », focus rendu au bouton), vignettes sélectionnables, légende de provenance. Sans photographie : panneau « Photo indisponible » explicite.
 */
export function ProductGallery({ product }: { product: Pick<Product, 'images' | 'name'> }) {
  const photos = product.images.filter((i) => !i.isPlaceholder);
  const [i, setI] = useState(0);
  const [zoom, setZoom] = useState(false);
  const cur = photos[Math.min(i, Math.max(0, photos.length - 1))] ?? null;
  return (
    <View testID="gallery" style={{ gap: spacing.sm }}>
      <View>
        <ProductPhoto image={cur} name={product.name} variant="gallery" eager testID="gallery-photo" />
        {cur ? (
          <Pressable testID="gallery-zoom" accessibilityRole="button" accessibilityLabel={t(`Agrandir la photo : ${product.name}`)} onPress={() => setZoom(true)}
            style={{ position: 'absolute', right: spacing.sm, top: spacing.sm, width: layout.touchTarget, height: layout.touchTarget, borderRadius: layout.touchTarget / 2, backgroundColor: colors.surface, borderWidth: borders.strong, borderColor: colors.borderStrong, alignItems: 'center', justifyContent: 'center' }}>
            <Ionicons name="expand" size={iconSizes.lg - 2} color={colors.ink} />
          </Pressable>
        ) : null}
      </View>
      {photos.length > 1 ? (
        <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
          {photos.map((p, k) => (
            <Pressable key={p.path} testID={`gallery-thumb-${k}`} accessibilityRole="button" accessibilityLabel={t(`Photo ${k + 1} sur ${photos.length}`)} accessibilityState={{ selected: i === k }} onPress={() => setI(k)} style={{ width: 72, minHeight: 56 }}>
              <ProductPhoto image={p} name={product.name} variant="thumb" />
            </Pressable>
          ))}
        </View>
      ) : null}
      {cur ? <PhotoCredit image={cur} /> : (
        <Text variant="caption" muted testID="photo-none">Aucune photographie autorisée n'est enregistrée pour cette référence : « Photo indisponible » est affiché plutôt que l'image d'une autre pièce.</Text>
      )}
      <AccessibleDialog visible={zoom} onClose={() => setZoom(false)} title={`Photo : ${product.name}`} testID="gallery-dialog">
        {cur ? <View style={{ gap: spacing.md }}><ProductPhoto image={cur} name={product.name} variant="gallery" eager showBadge={false} testID="gallery-photo-zoom" /><PhotoCredit image={cur} /></View> : null}
      </AccessibleDialog>
    </View>
  );
}

// ---- barre d'achat fixe (téléphone) -------------------------------------------------------------------------------------------------
/**
 * UNE stratégie de placement : la barre est ancrée en bas de la zone de contenu de la page ; la barre de navigation inférieure (et ses zones sûres) est un autre bloc
 * sous cette zone, donc les deux ne se chevauchent jamais. La page réserve `STICKY_BAR_SPACE` en bas de son défilement : aucun contenu n'est masqué.
 */
export const STICKY_BAR_SPACE = 120;
export function StickyPurchaseBar({ price, children, notice }: { price: string; children: React.ReactNode; notice?: React.ReactNode }) {
  const bp = useBreakpoint();
  if (bp !== 'phone') return null;
  return (
    <View testID="sticky-purchase" style={{ position: 'absolute', left: 0, right: 0, bottom: 0, backgroundColor: colors.surface, borderTopWidth: borders.strong, borderColor: colors.borderStrong, padding: spacing.md, gap: spacing.sm, zIndex: zIndex.bar, ...shadows.raised }}>
      {notice}
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.md }}>
        <View>
          <Text variant="caption" muted>Prix unitaire</Text>
          <Text variant="heading" testID="sticky-price" style={{ fontVariant: ['tabular-nums'] }}>{price}</Text>
        </View>
        <View style={{ flex: 1, maxWidth: 260 }}>{children}</View>
      </View>
    </View>
  );
}
