/**
 * Accueil : composition ÉDITORIALE (pas une grille de cartes répétée).
 *  1. Introduction : titre lié au besoin (remettre un équipement en service), recherche, accès direct au catalogue ; à droite, le dégradé thermique (jade → menthe → ambre)
 *     et UNE photographie réelle d'une pièce, libellée comme photo illustrative d'une famille. Le texte reste sur la zone jade opaque.
 *  2. Film de présentation (30 s) dans un cadre en verre strié, sur une seconde zone thermique ; lecture à l'initiative de l'utilisateur.
 *  3. Entrées par secteur sur une trame technique : automobile, aéronautique civile, industrie ; les nombres de références viennent du catalogue.
 *  4. Familles de pièces, dernières références, engagements, demandes de réparation.
 * Effets (verre, reflets, trame) : packages/ui/src/effects.tsx (React Native pur : dégradés `backgroundImage`, stries et traits en View ; même rendu sur Android, iOS et web).
 */
import React, { useState } from 'react';
import { TextInput, View, useWindowDimensions } from 'react-native';
import { router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { BlueprintGrid, Button, Caustics, Card, ProductPhoto, Screen, Text, ThermalSurface, useBreakpoint, useLang, t } from '@reloop/ui';
import { borders, categoryLabel, colors, gradients, iconSizes, radii, sectorLabel, spacing } from '@reloop/design-tokens';
import type { Sector } from '@reloop/shared-types';
import { useAuth } from '@reloop/auth';
import { ProductCard } from '../components/CatalogUi';
import { HomeVideo } from './HomeVideo';
import { HERO_PHOTO, SECTOR_PHOTOS } from './homeMedia';
import { useReferentials } from '../services/referentials';
import { useProducts, useShopProducts } from '../services/queries';

const ON_HERO = '#FFFFFF';
const FAMILY_ICON: Record<string, React.ComponentProps<typeof Ionicons>['name']> = { PUMP: 'water-outline', ELECTRONIC_BOARD: 'hardware-chip-outline', MOTOR: 'cog-outline', SENSOR: 'pulse-outline', ACCESSORY: 'link-outline' };

/** Autres secteurs du référentiel : ceux qui ont des références sont explorables, les autres sont annoncés comme accueillis mais vides (aucune offre inventée). */
function OtherSectors() {
  const { allSectors } = useReferentials();
  const others = allSectors.filter((s) => !Object.keys(SECTOR_PHOTOS).includes(s.code));
  if (others.length === 0) return null;
  const present = others.filter((s) => (s.productCount ?? 0) > 0);
  return (
    <View testID="home-other-sectors" style={{ gap: spacing.sm }}>
      <Text variant="small" muted>ReLoop Market accueille aussi : {others.map((s) => s.label).join(' · ')}.{present.length === 0 ? ' Aucune référence publiée dans ces secteurs pour le moment.' : ''}</Text>
      {present.length ? (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
          {present.map((s) => <Button key={s.code} testID={`home-sector-go-${s.code}`} label={`${s.label} (${s.productCount})`} variant="secondary" onPress={() => router.push({ pathname: '/catalog', params: { sector: s.code } })} />)}
        </View>
      ) : null}
    </View>
  );
}

/** Entrée de secteur : photo illustrative (légendée), nom du secteur, nombre de références RÉEL du catalogue, accès au catalogue filtré. */
function SectorEntry({ sector, count, row, large }: { sector: keyof typeof SECTOR_PHOTOS; count?: number; row: boolean; large?: boolean }) {
  const { image, caption } = SECTOR_PHOTOS[sector];
  return (
    <View testID={`home-sector-${sector}`} style={{ ...(row ? { flex: large ? 1.25 : 1, flexBasis: 0 } : { width: '100%' }), minWidth: 0, backgroundColor: colors.surface, borderRadius: radii.xl, borderWidth: borders.strong, borderColor: colors.borderStrong, overflow: 'hidden' }}>
      <ProductPhoto image={image} name={caption} variant="card" showBadge testID={`home-sector-photo-${sector}`} />
      <View style={{ padding: spacing.lg, gap: spacing.sm }}>
        <Text variant="heading" accessibilityRole="header">{sectorLabel[sector]}</Text>
        <Text variant="small" muted>{caption}. Photo illustrative d'une famille de pièces : elle ne montre pas une référence du catalogue.</Text>
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
          <Text variant="small" style={{ fontWeight: '700', color: colors.accentStrong }} testID={`home-sector-count-${sector}`}>{count === undefined ? 'Références : connectez-vous pour les consulter' : `${count} référence${count > 1 ? 's' : ''} publiée${count > 1 ? 's' : ''}`}</Text>
          <Button testID={`home-sector-go-${sector}`} label="Voir les références" variant="secondary" accessibilityLabel={`Voir les références du secteur ${sectorLabel[sector]}`} onPress={() => router.navigate({ pathname: '/catalog', params: { sector } } as never)} />
        </View>
      </View>
    </View>
  );
}

export default function Home() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { status, user, signIn, signUp } = useAuth();
  const { width } = useWindowDimensions();
  const bp = useBreakpoint();
  const wide = width >= 900;
  const threeCols = width >= 1200;
  const [search, setSearch] = useState('');
  const go = () => router.navigate((search.trim() ? { pathname: '/catalog', params: { q: search.trim() } } : '/catalog') as never);
  const featured = useShopProducts({ search: '', sort: 'UPDATED_DESC', page: 1, pageSize: 4 });
  const featuredItems = featured.data?.items ?? [];
  const auto = useProducts({ search: '', sector: 'AUTOMOTIVE', sort: 'NAME_ASC', page: 1, pageSize: 1 });
  const aero = useProducts({ search: '', sector: 'AERONAUTICS', sort: 'NAME_ASC', page: 1, pageSize: 1 });
  const indus = useProducts({ search: '', sector: 'INDUSTRIAL', sort: 'NAME_ASC', page: 1, pageSize: 1 });
  const cols = bp === 'phone' ? 1 : bp === 'tablet' ? 2 : 4;

  return (
    <Screen testID="home" scroll>
      {/* 1. Introduction ------------------------------------------------------------------------------------------------------- */}
      <View style={{ flexDirection: wide ? 'row' : 'column', borderRadius: radii.xl, overflow: 'hidden', borderWidth: borders.strong, borderColor: colors.borderStrong, backgroundColor: gradients.hero[1] }}>
        <View style={{ flex: wide ? 1.15 : undefined, backgroundColor: gradients.hero[1], padding: wide ? spacing.xl : spacing.lg, gap: spacing.md, justifyContent: 'center', zIndex: 1 }}>
          <View style={{ alignSelf: 'flex-start', backgroundColor: colors.highlight, borderRadius: radii.pill, paddingHorizontal: spacing.md, paddingVertical: 2 }}>
            <Text variant="caption" style={{ color: '#172033', fontWeight: '700' }}>Automobile et aéronautique en priorité · tous secteurs techniques</Text>
          </View>
          <Text variant="display" accessibilityRole="header" style={{ color: ON_HERO, fontWeight: '800' }}>La pièce de réemploi qui remet votre équipement en service.</Text>
          <Text style={{ color: ON_HERO }}>Cherchez par référence, par secteur ou par panne : vous voyez la disponibilité réelle, la compatibilité documentée et la provenance de chaque photo.</Text>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, backgroundColor: colors.surface, borderWidth: borders.strong, borderColor: colors.borderStrong, borderRadius: radii.pill, paddingLeft: spacing.md, minHeight: 48 }}>
            <Ionicons name="search" size={iconSizes.md} color={colors.inkMuted} />
            <TextInput testID="home-search" accessibilityLabel={t('Rechercher une pièce')} placeholder={t('Rechercher une pièce')} placeholderTextColor={colors.inkMuted} value={search} onChangeText={setSearch} onSubmitEditing={go} returnKeyType="search"
              style={[{ flex: 1, minWidth: 0, color: colors.ink, minHeight: 44, fontSize: 16 }, { outlineStyle: 'none' } as object]} />
            <Button testID="home-search-go" label="Chercher" onPress={go} style={{ margin: 3, minHeight: 40, flexShrink: 0, paddingHorizontal: spacing.md }} />
          </View>
          {status === 'signedIn' ? (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
              <Button testID="home-catalog" label="Parcourir le catalogue" variant="highlight" onPress={() => router.navigate('/catalog')} />
              <Button testID="home-orders" label="Mes commandes" variant="secondary" onPress={() => router.navigate('/orders')} />
            </View>
          ) : (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
              <Button testID="home-catalog-public" label="Explorer le catalogue" variant="highlight" onPress={() => router.navigate('/catalog')} />
              <Button testID="home-signin" label="Se connecter" variant="secondary" onPress={() => void signIn('/dashboard')} />
              <Button testID="home-signup" label="Créer un compte" variant="secondary" onPress={() => void signUp('/account')} />
            </View>
          )}
          {user?.username ? <Text variant="small" style={{ color: ON_HERO }}>Connecté : {user.username}</Text> : null}
        </View>
        <ThermalSurface testID="hero-thermal" style={{ flex: wide ? 1 : undefined, padding: wide ? spacing.xl : spacing.lg, justifyContent: 'center', minHeight: wide ? 380 : undefined }}>
          <Caustics testID="hero-caustics" />
          <View testID="hero-art" style={{ gap: spacing.sm }}>
            <ProductPhoto image={HERO_PHOTO} name="Connecteur circulaire multibroches" variant="hero" eager testID="hero-photo" />
            <View style={{ backgroundColor: colors.mint, borderRadius: radii.md, padding: spacing.sm }}>
              <Text variant="caption" style={{ color: colors.ink }} testID="hero-caption">Connecteur circulaire multibroches : photo illustrative d'une famille de pièces, pas une référence du catalogue. Domaine public (ITT Cannon).</Text>
            </View>
          </View>
        </ThermalSurface>
      </View>

      {/* Qui, pour quoi, comment : lisible sans compte ---------------------------------------------------------------------------- */}
      <View testID="home-about" style={{ gap: spacing.md }}>
        <Text variant="heading" accessibilityRole="header">Qu'est-ce que ReLoop Market ?</Text>
        <Text>Une place de marché de pièces, moteurs et équipements de réemploi ou reconditionnés, pour les particuliers et les professionnels qui veulent remettre un matériel en service : trouver la bonne référence, savoir d'où elle vient, la commander et la suivre.</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
          {([['search-outline', 'Rechercher', 'Par désignation, référence, fabricant, secteur ou catégorie.'], ['document-text-outline', 'Consulter les informations', 'Nature, état, prix, caractéristiques connues, compatibilités documentées, photos créditées.'],
            ['cart-outline', 'Commander', 'Avec un compte : disponibilité réelle et stock réservé à la confirmation.'], ['cube-outline', 'Suivre', 'Commandes, livraisons et demandes de réparation dans « Mon espace ».']] as const).map(([icon, title, text], i) => (
            <View key={title} testID={`home-step-${i + 1}`} style={{ flexGrow: 1, flexBasis: cols === 1 ? '100%' : 220, gap: spacing.xs, padding: spacing.md, backgroundColor: colors.surface, borderRadius: radii.lg, borderWidth: borders.thin, borderColor: colors.border }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm }}><Ionicons name={icon} size={iconSizes.md} color={colors.accentStrong} /><Text variant="heading">{title}</Text></View>
              <Text variant="small" muted>{text}</Text>
            </View>
          ))}
        </View>
        <Text variant="small" muted>Services disponibles : demandes de réparation avec propositions de pièces, et assistant pour les clients connectés.</Text>
        <Button testID="home-how" label="Fonctionnement détaillé" variant="secondary" style={{ alignSelf: 'flex-start' }} onPress={() => router.push('/about')} />
      </View>

      {/* 2. Film de présentation, cadre en verre strié sur zone thermique ---------------------------------------------------------- */}
      <ThermalSurface testID="home-video-zone" style={{ borderRadius: radii.xl, padding: wide ? spacing.xl : spacing.md }}>
        <FlutedFrame><HomeVideo /></FlutedFrame>
      </ThermalSurface>

      {/* 3. Secteurs sur trame technique --------------------------------------------------------------------------------------------- */}
      <BlueprintGrid testID="home-sectors" style={{ borderRadius: radii.xl, padding: wide ? spacing.xl : spacing.md, gap: spacing.lg, borderWidth: borders.thin, borderColor: colors.border }}>
        <View style={{ gap: spacing.xs }}>
          <Text variant="heading" accessibilityRole="header">Parcourir par secteur</Text>
          <Text variant="small" muted>Les secteurs sont un filtre du catalogue : ils n'attestent aucune certification des pièces.</Text>
        </View>
        <View style={{ flexDirection: threeCols ? 'row' : 'column', gap: spacing.lg, alignItems: 'stretch' }}>
          <SectorEntry sector="AUTOMOTIVE" count={auto.data?.total} row={threeCols} large />
          <SectorEntry sector="AERONAUTICS" count={aero.data?.total} row={threeCols} />
          <SectorEntry sector="INDUSTRIAL" count={indus.data?.total} row={threeCols} />
        </View>
        <OtherSectors />
      </BlueprintGrid>

      {/* 4. Familles de pièces ---------------------------------------------------------------------------------------------------------- */}
      <View style={{ gap: spacing.md }}>
        <Text variant="heading" accessibilityRole="header">Familles de pièces</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
          {Object.entries(categoryLabel).map(([k, label]) => (
            <Button key={k} testID={`home-cat-${k}`} label={label} variant="secondary" accessibilityLabel={`Catégorie ${label}`} onPress={() => router.push({ pathname: '/catalog', params: { category: k } })} />
          ))}
        </View>
      </View>

      {featuredItems.length > 0 ? (
        <View style={{ gap: spacing.md }} testID="featured">
          <Text variant="heading" accessibilityRole="header">Dernières références mises à jour</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg }}>
            {featuredItems.map((p) => (
              <View key={p.productId} style={{ width: cols === 1 ? '100%' : cols === 2 ? '48.5%' : '23.5%' }}>
                <ProductCard product={p} availability={p.availability} />
              </View>
            ))}
          </View>
        </View>
      ) : null}

      <View testID="trust-strip" style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
        {([['shield-checkmark-outline', 'Pièces contrôlées', 'Chaque exemplaire est contrôlé et noté (grade A, B ou C) avant d\'être proposé.'], ['git-compare-outline', 'Compatibilité expliquée', "Vous voyez pourquoi une pièce vous est proposée, et pourquoi une autre ne l'est pas."],
          ['hand-left-outline', 'Rien sans votre accord', "Aucune pièce n'est réservée avant que vous ayez accepté la proposition."]] as const).map(([icon, title, text]) => (
          <View key={title} style={{ flexGrow: 1, flexBasis: 240, flexDirection: 'row', gap: spacing.md, alignItems: 'flex-start', padding: spacing.md, backgroundColor: colors.surface, borderRadius: radii.lg, borderWidth: borders.strong, borderColor: colors.borderStrong }}>
            <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.mint, borderWidth: borders.thin, borderColor: colors.secondaryStrong, alignItems: 'center', justifyContent: 'center' }}><Ionicons name={icon} size={22} color={colors.secondaryStrong} /></View>
            <View style={{ flex: 1, gap: 2 }}><Text variant="heading">{title}</Text><Text variant="small" muted>{text}</Text></View>
          </View>
        ))}
      </View>

      <View style={{ gap: spacing.md }}>
        <Text variant="heading" accessibilityRole="header">{status === 'signedIn' ? 'Mes demandes de réparation' : 'Une panne à résoudre ?'}</Text>
        <Card testID="home-repairs" accessibilityLabel={t(status === 'signedIn' ? 'Mes demandes de réparation' : 'Demandes de réparation')} onPress={() => router.push('/repairs')} style={{ gap: spacing.xs }}>
          <Text variant="heading">Trouver une pièce pour ma machine</Text>
          <Text muted>Décrivez la panne : nous cherchons les pièces compatibles, contrôlées et disponibles, et nous vous expliquons chaque proposition. Rien n'est réservé sans votre accord.</Text>
          <Text variant="small" style={{ color: colors.accentStrong, fontWeight: '700' }}>{status === 'signedIn' ? 'Ouvrir mes demandes de réparation' : 'Se connecter pour faire une demande'}</Text>
        </Card>
      </View>
    </Screen>
  );
}

/** Cadre en verre strié autour du film : surface quasi opaque, texte et commandes sur fond stable (voir effects.tsx). */
function FlutedFrame({ children }: { children: React.ReactNode }) {
  const { width } = useWindowDimensions();
  return <FlutedGlassBox style={{ borderRadius: radii.xl, padding: width >= 900 ? spacing.xl : spacing.md }}>{children}</FlutedGlassBox>;
}
import { FlutedGlass as FlutedGlassBox } from '@reloop/ui';
