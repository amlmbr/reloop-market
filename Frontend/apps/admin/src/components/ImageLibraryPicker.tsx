/**
 * Bibliothèque d'images partagée (ADR-038, ADR-040) : miniatures, recherche et filtres (secteur, catégorie, nature de la photo, fabricant, modèle), pagination exécutée par l'API.
 * Choisir une image n'en crée aucune copie ; la retirer d'un produit ne la supprime pas. La nature de chaque photo est toujours affichée : une illustration n'est jamais la pièce vendue.
 */
import React, { useState } from 'react';
import { Pressable, ScrollView, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { describeError } from '@reloop/api-client';
import { AccessibleDialog, Button, EmptyState, ErrorState, LoadingList, ProductPhoto, Text, TextField, t } from '@reloop/ui';
import { borders, colors, radii, spacing } from '@reloop/design-tokens';
import type { LibraryImage, ProductImage } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { useReferentials } from '../services/referentials';

export const NATURE_OF_PHOTO: Record<LibraryImage['representation'], string> = { instance: "Photo de l'exemplaire", model: 'Photo du modèle', family: 'Illustration de famille' };
const PAGE_SIZE = 12;

/** Une image de bibliothèque sous la forme attendue par le composant photo commun (fichier envoyé ou fichier statique du jeu de démonstration). */
export const asProductImage = (i: LibraryImage): ProductImage => ({ path: i.path, alt: i.alt, source: i.source, license: i.license, credit: i.credit, assetId: i.id, representation: i.representation,
  width: i.width, height: i.height, isPlaceholder: false });

function Chips({ label, options, value, onChange, testPrefix }: { label: string; options: { code: string; label: string }[]; value: string; onChange: (v: string) => void; testPrefix: string }) {
  if (options.length === 0) return null;
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.xs, alignItems: 'center' }} accessibilityRole="toolbar" accessibilityLabel={t(`Filtrer : ${label}`)}>
      <Text variant="caption" muted>{label} :</Text>
      {[{ code: '', label: 'Tous' }, ...options].map((o) => (
        <Button key={o.code || 'all'} testID={`${testPrefix}-${o.code || 'all'}`} label={o.label} variant={value === o.code ? 'primary' : 'ghost'} selected={value === o.code} onPress={() => onChange(o.code)} />
      ))}
    </View>
  );
}

export function ImageLibraryPicker({ visible, onClose, onSelect }: { visible: boolean; onClose: () => void; onSelect: (image: LibraryImage) => void }) {
  const api = useApi();
  const ref = useReferentials(visible);
  const [q, setQ] = useState('');
  const [sector, setSector] = useState('');
  const [category, setCategory] = useState('');
  const [representation, setRepresentation] = useState('');
  const [manufacturer, setManufacturer] = useState('');
  const [model, setModel] = useState('');
  const [page, setPage] = useState(1);
  const change = (set: (v: string) => void) => (v: string) => { set(v); setPage(1); };
  const list = useQuery({
    queryKey: ['image-library', q, sector, category, representation, manufacturer, model, page], enabled: visible, placeholderData: (p) => p,
    queryFn: () => api.imageLibrary({ q: q.trim() || undefined, sector: sector || undefined, category: category || undefined, representation: representation || undefined,
      manufacturer: manufacturer || undefined, model: model || undefined, page, pageSize: PAGE_SIZE }),
  });
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / PAGE_SIZE)) : 1;
  const facet = (values: string[]) => values.map((v) => ({ code: v, label: v }));
  return (
    <AccessibleDialog visible={visible} onClose={onClose} title="Bibliothèque d'images" testID="library-picker">
      <ScrollView style={{ flexShrink: 1 }} contentContainerStyle={{ gap: spacing.sm }} keyboardShouldPersistTaps="handled">
        <TextField label="Rechercher (titre, description, fabricant, modèle)" value={q} onChangeText={change(setQ)} testID="library-search" />
        <Chips label="Secteur" testPrefix="library-sector" options={ref.sectors} value={sector} onChange={change(setSector)} />
        <Chips label="Catégorie" testPrefix="library-category" options={ref.categories} value={category} onChange={change(setCategory)} />
        <Chips label="Nature de la photo" testPrefix="library-nature" options={Object.entries(NATURE_OF_PHOTO).map(([code, label]) => ({ code, label }))} value={representation} onChange={change(setRepresentation)} />
        <Chips label="Fabricant" testPrefix="library-manufacturer" options={facet(list.data?.facets.manufacturers ?? [])} value={manufacturer} onChange={change(setManufacturer)} />
        <Chips label="Modèle" testPrefix="library-model" options={facet(list.data?.facets.models ?? [])} value={model} onChange={change(setModel)} />
        {list.isLoading ? <LoadingList testID="library-loading" /> : list.isError ? <ErrorState testID="library-error" message={describeError(list.error)} onRetry={() => void list.refetch()} />
          : list.data && list.data.items.length === 0 ? <EmptyState testID="library-empty" title="Aucune image" hint="Modifiez la recherche ou les filtres, ou importez une nouvelle image." />
          : (
            <>
              <Text variant="caption" muted testID="library-count">{`${list.data?.total} image${(list.data?.total ?? 0) > 1 ? 's' : ''} · page ${page} sur ${pages}`}</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
                {list.data?.items.map((i) => (
                  <Pressable key={i.id} testID={`library-item-${i.id}`} accessibilityRole="button" accessibilityLabel={t(`Choisir : ${i.title}, ${NATURE_OF_PHOTO[i.representation]}`)} onPress={() => onSelect(i)}
                    style={({ pressed }) => ({ width: 176, gap: spacing.xs, padding: spacing.xs, borderRadius: radii.md, borderWidth: borders.thin, borderColor: colors.border, opacity: pressed ? 0.85 : 1 })}>
                    <ProductPhoto image={asProductImage(i)} name={i.title} variant="card" showBadge={false} />
                    <Text variant="small" numberOfLines={2}>{i.title}</Text>
                    <Text variant="caption" muted>{NATURE_OF_PHOTO[i.representation]} · {i.license}</Text>
                    <Text variant="caption" muted numberOfLines={1}>{i.usedBy.length ? `Utilisée par ${i.usedBy.length} produit(s)` : 'Non utilisée'}</Text>
                  </Pressable>
                ))}
              </View>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                <Button testID="library-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((p) => p - 1)} />
                <Button testID="library-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((p) => p + 1)} />
              </View>
            </>
          )}
      </ScrollView>
    </AccessibleDialog>
  );
}
