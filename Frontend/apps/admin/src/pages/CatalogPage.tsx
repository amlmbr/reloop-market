/**
 * Route « /catalog » : tableau de gestion des PRODUITS (références du catalogue MongoDB) — recherche par nom, référence et description, filtres (catégorie, secteur, statut,
 * état de publication), tri et pagination exécutés par l'API GraphQL, disponibilité lue auprès de Stock, détail dépliable, formulaire de création et de modification
 * (versions optimistes), archivage. Tableau sur bureau, cartes sur téléphone et tablette.
 * Le tableau n'est qu'une REPRÉSENTATION : le catalogue possède la référence et ses caractéristiques, Stock possède les quantités, les exemplaires et les contrôles.
 */
import React, { useEffect, useState } from 'react';
import { useLocalSearchParams } from 'expo-router';
import { Platform, ScrollView, View } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, CollapsibleFilters, EmptyState, ErrorState, LoadingList, Notice, ProductPhoto, Text, TextField, formatDateTime, formatMoney, useBreakpoint, useLang, t } from '@reloop/ui';
import { colors, spacing } from '@reloop/design-tokens';
import { UPLOADED_PREFIX } from '@reloop/ui';
import type { ProductImageMeta } from '@reloop/api-client';
import type { Availability, Category, Lifecycle, LibraryImage, Nature, Product, ProductImage, ProductSort, ProductStatus, Sector } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed } from '../services/queries';
import { useReferentials } from '../services/referentials';
import { ImageLibraryPicker, NATURE_OF_PHOTO, asProductImage } from '../components/ImageLibraryPicker';

const SORTS: { id: ProductSort; label: string }[] = [
  { id: 'NAME_ASC', label: 'Nom A→Z' }, { id: 'SKU_ASC', label: 'Référence A→Z' }, { id: 'PRICE_ASC', label: 'Prix croissant' }, { id: 'PRICE_DESC', label: 'Prix décroissant' }, { id: 'UPDATED_DESC', label: 'Modifiés récemment' },
];
const CONDITIONS = [['REFURBISHED', 'Reconditionné'], ['REUSED_TESTED', 'Réemploi testé'], ['USED', 'Occasion'], ['NEW_SURPLUS', 'Neuf (surplus)']] as const;
const NOT_SET = 'Non renseigné';
const TABLE_MIN_WIDTH = 1100;

type FieldKind = 'int' | 'text' | 'list' | 'dims';
interface FieldSpec { key: string; label: string; kind: FieldKind }
/** Champs d'attributs des catégories qui en imposent (validation du service catalogue, seule autorité). Une catégorie ajoutée au référentiel n'en impose aucun. */
const FIELDS: Record<string, FieldSpec[]> = {
  PUMP: [{ key: 'voltage', label: 'Tension (V)', kind: 'int' }, { key: 'flow_rate', label: 'Débit (L/h)', kind: 'int' }, { key: 'pressure', label: 'Pression (unité non confirmée)', kind: 'int' }, { key: 'dimensions', label: 'Dimensions L×l×h (mm), ex. 120x80x60', kind: 'dims' }],
  ELECTRONIC_BOARD: [{ key: 'manufacturer_reference', label: 'Référence fabricant', kind: 'text' }, { key: 'connectors', label: 'Connecteurs (séparés par des virgules)', kind: 'list' }, { key: 'revision', label: 'Révision', kind: 'text' }],
  MOTOR: [{ key: 'voltage', label: 'Tension (V)', kind: 'int' }, { key: 'power_w', label: 'Puissance (W)', kind: 'int' }, { key: 'rotation_speed_rpm', label: 'Vitesse (tr/min)', kind: 'int' }],
  SENSOR: [{ key: 'measurement_type', label: 'Grandeur mesurée', kind: 'text' }, { key: 'range', label: 'Plage de mesure', kind: 'text' }, { key: 'power_supply', label: 'Alimentation', kind: 'text' }],
  ACCESSORY: [{ key: 'accessory_type', label: "Type d'accessoire", kind: 'text' }],
};

function toForm(category: Category, attrs: Record<string, unknown>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const f of FIELDS[category] ?? []) {
    const v = attrs[f.key];
    if (v === undefined || v === null) out[f.key] = '';
    else if (f.kind === 'list') out[f.key] = (v as string[]).join(', ');
    else if (f.kind === 'dims') { const d = v as Record<string, number>; out[f.key] = [d.length_mm, d.width_mm, d.height_mm].every((x) => x !== undefined) ? `${d.length_mm}x${d.width_mm}x${d.height_mm}` : ''; }
    else out[f.key] = String(v);
  }
  return out;
}

/** Valeur d'un attribut pour le détail : lisible, avec son libellé ; un attribut absent porte un libellé clair. */
function attributeText(spec: FieldSpec, v: unknown): string {
  if (v === undefined || v === null || v === '') return NOT_SET;
  if (spec.key === 'pressure') return `${String(v)} (unité non confirmée)`;            // aucune source ne fixe l'unité
  if (spec.kind === 'list') return (v as string[]).join(', ');
  if (spec.kind === 'dims') { const d = v as Record<string, number>; return `${d.length_mm ?? '?'} × ${d.width_mm ?? '?'} × ${d.height_mm ?? '?'} mm`; }
  return String(v);
}

/** Retourne les attributs typés ou la liste des erreurs de saisie (le serveur revalide de toute façon). */
function fromForm(category: Category, form: Record<string, string>): { attrs?: Record<string, unknown>; errors: string[] } {
  const attrs: Record<string, unknown> = {};
  const errors: string[] = [];
  for (const f of FIELDS[category] ?? []) {
    const raw = (form[f.key] ?? '').trim();
    if (!raw) { attrs[f.key] = null; continue; }                                   // inconnu : « non renseigné », jamais une valeur inventée
    if (f.kind === 'int') { const n = Number(raw); if (!Number.isInteger(n) || n <= 0) errors.push(`${f.label} : entier strictement positif attendu`); else attrs[f.key] = n; }
    else if (f.kind === 'list') attrs[f.key] = raw.split(',').map((s) => s.trim()).filter(Boolean);
    else if (f.kind === 'dims') {
      const m = /^(\d+)\s*[x×]\s*(\d+)\s*[x×]\s*(\d+)$/i.exec(raw);
      if (!m) errors.push(`${f.label} : format 120x80x60 attendu`); else attrs[f.key] = { length_mm: +m[1], width_mm: +m[2], height_mm: +m[3] };
    } else attrs[f.key] = raw;
  }
  return { attrs, errors };
}

function Choice({ label, selected, onPress, testID }: { label: string; selected: boolean; onPress: () => void; testID?: string }) {
  return <Button testID={testID} label={label} variant={selected ? 'primary' : 'secondary'} selected={selected} onPress={onPress} />;
}

const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const PHOTO_MAX = 5_000_000;
const REPRESENTATIONS: { id: ProductImageMeta['representation']; label: string; hint: string }[] = [
  { id: 'instance', label: "De l'exemplaire", hint: "photo de la pièce réellement vendue" },
  { id: 'model', label: 'Du modèle', hint: 'photo du modèle ou de la référence exacte' },
  { id: 'family', label: 'Illustrative', hint: "photo d'une famille de pièces : elle ne montre pas la pièce vendue" },
];

/** Sélection d'une photographie (web). Retourne le fichier tel quel : le serveur le valide, le réduit et le réencode (ADR-038). */
function pickPhoto(): Promise<File | null> {
  return new Promise((resolve) => {
    if (Platform.OS !== 'web') { resolve(null); return; }
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = PHOTO_TYPES.join(',');
    input.setAttribute('data-testid', 'f-photo-input');
    input.onchange = () => resolve(input.files?.[0] ?? null);
    input.click();
  });
}

/** Identifiant de bibliothèque d'une image portée par une fiche (envoi récent « UP-… » ou image du jeu de démonstration). */
const imageIdOf = (i: ProductImage): string => (i.assetId?.startsWith('UP-') ? i.assetId.slice(3) : i.assetId ?? i.path.slice(UPLOADED_PREFIX.length).replace(/\.jpg$/, ''));

function ProductForm({ product, onDone, onCancel }: { product?: Product; onDone: (p: Product, warning?: string) => void; onCancel: () => void }) {
  const api = useApi();
  const ref = useReferentials();
  const qc = useQueryClient();
  const [sku, setSku] = useState(product?.sku ?? '');
  const [name, setName] = useState(product?.name ?? '');
  const [category, setCategory] = useState<Category>(product?.category ?? 'PUMP');
  const [description, setDescription] = useState(product?.description ?? '');
  const [price, setPrice] = useState(product ? (product.priceCents / 100).toFixed(2).replace('.', ',') : '');
  const [condition, setCondition] = useState<string | null>(product?.condition ?? null);
  const [sector, setSector] = useState<Sector | null>(product?.sector ?? null);
  const [nature, setNature] = useState<Nature | null>(product?.nature ?? null);
  // Image : trois choix (bibliothèque, import, aucune) ; en modification, « conserver » est le choix par défaut.
  const [fromLibrary, setFromLibrary] = useState<LibraryImage | null>(null);
  const [removeAll, setRemoveAll] = useState(false);
  const [picking, setPicking] = useState(false);
  const [title, setTitle] = useState('');
  const [manufacturer, setManufacturer] = useState('');
  const [model, setModel] = useState('');
  const [family, setFamily] = useState(product?.equipmentFamily ?? '');
  const [brand, setBrand] = useState(product?.brand ?? '');
  const [mfr, setMfr] = useState(product?.manufacturerRef ?? '');
  const [publish, setPublish] = useState(product?.lifecycle === 'PUBLISHED');
  const [form, setForm] = useState<Record<string, string>>(product ? toForm(product.category, product.attributes) : {});
  const [problems, setProblems] = useState<string[]>([]);
  // Photographie (facultative, création seulement) : laisser vide est un état valide, la boutique affiche alors « Photo indisponible ».
  const [photo, setPhoto] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [representation, setRepresentation] = useState<ProductImageMeta['representation']>('model');
  const [alt, setAlt] = useState('');
  const [credit, setCredit] = useState('');
  const [license, setLicense] = useState('');
  const [photoSource, setPhotoSource] = useState('');
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  const choosePhoto = async () => {
    const f = await pickPhoto();
    if (!f) return;
    if (!PHOTO_TYPES.includes(f.type)) { setProblems(['Photographie : JPEG, PNG ou WebP uniquement']); return; }
    if (f.size > PHOTO_MAX) { setProblems(['Photographie : 5 Mo au plus']); return; }
    setProblems([]);
    setFromLibrary(null);
    setRemoveAll(false);
    setPhoto(f);
    setPreview(URL.createObjectURL(f));
    setAlt((a) => a || `Photographie de ${name.trim() || 'la pièce'}`);
  };
  const clearPhoto = () => { setPhoto(null); setPreview(null); };
  const chooseNone = () => { clearPhoto(); setFromLibrary(null); setRemoveAll(true); };
  const keep = () => { clearPhoto(); setFromLibrary(null); setRemoveAll(false); };
  const picked = (i: LibraryImage) => { clearPhoto(); setRemoveAll(false); setFromLibrary(i); setPicking(false); };

  /** Applique le choix d'image à une fiche existante ; les anciennes associations sont retirées (les images restent dans la bibliothèque). */
  const applyImage = async (saved: Product): Promise<string | undefined> => {
    const previous = product ? product.images.filter((i) => !i.isPlaceholder).map(imageIdOf) : [];
    try {
      if (fromLibrary) await api.attachLibraryImage(saved.productId, fromLibrary.id, true);
      else if (photo) {
        const sent = await api.uploadProductImage(saved.productId, photo, { representation, alt: alt.trim(), credit: credit.trim(), license: license.trim(), source: photoSource.trim(),
          title: title.trim(), manufacturer: manufacturer.trim(), model: model.trim() });
        for (const id of previous.filter((p) => p !== sent.id)) await api.removeProductImage(saved.productId, id);
      } else if (removeAll) for (const id of previous) await api.removeProductImage(saved.productId, id);
      return undefined;
    } catch (e) {
      return `${product ? 'Fiche enregistrée' : 'Produit créé'}, mais ${photo ? "la photographie n'a pas pu être envoyée" : "l'image n'a pas pu être mise à jour"} : ${describeError(e)} La fiche garde son état précédent pour l'image ; vous pouvez recommencer.`;
    }
  };

  const save = useMutation({
    mutationFn: async () => {
      const errs: string[] = [];
      if (!product && !/^[A-Z0-9][A-Z0-9-]{2,63}$/.test(sku)) errs.push('Référence (SKU) : 3 à 64 caractères, majuscules, chiffres et tirets');
      if (!name.trim()) errs.push('Nom : obligatoire');
      const euros = Number(price.replace(',', '.'));
      if (!price.trim() || !Number.isFinite(euros) || euros <= 0) errs.push('Prix : montant strictement positif attendu');
      if (brand.length > 80) errs.push('Marque : 80 caractères au plus');
      if (family.length > 120) errs.push("Famille d'équipement : 120 caractères au plus");
      if (mfr.length > 80) errs.push('Référence fabricant : 80 caractères au plus');
      if (photo) {
        if (!alt.trim()) errs.push('Photographie : description (texte alternatif) obligatoire');
        if (!credit.trim()) errs.push('Photographie : crédit (auteur) obligatoire');
        if (!license.trim()) errs.push('Photographie : licence ou droit d\'usage obligatoire');
      }
      const { attrs, errors } = fromForm(category, form);
      errs.push(...errors);
      if (errs.length) { setProblems(errs); throw new Error('VALIDATION_LOCALE'); }
      setProblems([]);
      const priceCents = Math.round(euros * 100);
      const descriptors = { sector: sector ?? undefined, nature: nature ?? undefined, equipmentFamily: family.trim() || undefined, brand: brand.trim() || undefined, manufacturerRef: mfr.trim() || undefined };
      const saved = product
        ? await api.updateProduct(product.productId, { name: name.trim(), description, priceCents, condition, ...descriptors, attributes: attrs, publish, expectedVersion: product.version })
        : await api.createProduct({ sku, name: name.trim(), category, description, priceCents, condition, ...descriptors, attributes: attrs, publish });
      // La fiche existe : un échec sur l'image ne la défait pas, il est annoncé clairement.
      return { product: saved, warning: await applyImage(saved) };
    },
    onSuccess: (r) => { void qc.invalidateQueries({ queryKey: ['admin-products'] }); void qc.invalidateQueries({ queryKey: ['image-library'] }); onDone(r.product, r.warning); },
  });

  const serverError = save.isError && (save.error as Error).message !== 'VALIDATION_LOCALE' ? save.error : null;
  return (
    <Card testID="product-form" style={{ gap: spacing.md }}>
      <Text variant="heading" accessibilityRole="header">{product ? `Modifier ${product.sku}` : 'Nouveau produit'}</Text>
      {product ? <Text variant="caption" muted>Version {product.version} : si quelqu'un d'autre modifie ce produit avant vous, l'enregistrement est refusé (conflit) plutôt que d'écraser ses changements. Votre saisie est conservée.</Text> : null}
      {!product ? <TextField label="Référence (SKU)" value={sku} onChangeText={(v) => setSku(v.toUpperCase())} testID="f-sku" autoCapitalize="characters" /> : null}
      <TextField label="Nom" value={name} onChangeText={setName} testID="f-name" />
      {!product ? (
        <View style={{ gap: spacing.xs }}>
          <Text variant="small" muted>Catégorie</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
            {ref.categories.map((c) => <Choice key={c.code} testID={`f-cat-${c.code}`} label={c.label} selected={category === c.code} onPress={() => { setCategory(c.code); setForm({}); }} />)}
          </View>
        </View>
      ) : <Badge label={ref.categoryName(category) ?? category} tone="info" />}
      <View style={{ gap: spacing.xs }}>
        <Text variant="small" muted>Secteur</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
          <Choice testID="f-sector-NONE" label={NOT_SET} selected={sector === null} onPress={() => setSector(null)} />
          {ref.sectors.map((s) => <Choice key={s.code} testID={`f-sector-${s.code}`} label={s.label} selected={sector === s.code} onPress={() => setSector(s.code)} />)}
        </View>
      </View>
      <View style={{ gap: spacing.xs }}>
        <Text variant="small" muted>Nature du produit</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
          {ref.natures.map((n) => <Choice key={n.code} testID={`f-nature-${n.code}`} label={n.label} selected={(nature ?? (category === 'MOTOR' ? 'MOTOR' : 'PART')) === n.code} onPress={() => setNature(n.code)} />)}
        </View>
      </View>
      <TextField label="Famille d'équipement (ex. véhicule léger, aviation légère)" value={family} onChangeText={setFamily} testID="f-family" />
      <TextField label="Marque" value={brand} onChangeText={setBrand} testID="f-brand" />
      <TextField label="Référence fabricant (si connue)" value={mfr} onChangeText={setMfr} testID="f-mfr" autoCapitalize="characters" />
      <TextField label="Description" value={description} onChangeText={setDescription} testID="f-description" multiline />
      <TextField label="Prix HT (€)" value={price} onChangeText={setPrice} testID="f-price" keyboardType="decimal-pad" />
      <View style={{ gap: spacing.xs }}>
        <Text variant="small" muted>État</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
          <Choice label="Non précisé" selected={condition === null} onPress={() => setCondition(null)} />
          {CONDITIONS.map(([id, l]) => <Choice key={id} label={l} selected={condition === id} onPress={() => setCondition(id)} />)}
        </View>
      </View>
      <Text variant="heading" accessibilityRole="header">Attributs — {ref.categoryName(category) ?? category}</Text>
      {(FIELDS[category] ?? []).length === 0 ? <Text variant="caption" muted>Cette catégorie n'impose aucun attribut.</Text> : null}
      {(FIELDS[category] ?? []).length > 0 ? <Text variant="caption" muted>Laissez vide une valeur inconnue : elle sera affichée « Non renseigné ».</Text> : null}
      {(FIELDS[category] ?? []).map((f) => (
        <TextField key={`${category}-${f.key}`} label={f.label} value={form[f.key] ?? ''} testID={`f-attr-${f.key}`}
          keyboardType={f.kind === 'int' ? 'number-pad' : 'default'} onChangeText={(v) => setForm((c) => ({ ...c, [f.key]: v }))} />
      ))}
      <View testID="photo-section" style={{ gap: spacing.sm }}>
          <Text variant="heading" accessibilityRole="header">Photographie (facultative)</Text>
          <Text variant="caption" muted>Choisissez une image de la bibliothèque, importez-en une nouvelle (elle y sera ajoutée) ou n'en mettez aucune : la fiche affichera « Photo indisponible ». JPEG, PNG ou WebP, 5 Mo au plus ; l'image est réduite et nettoyée de ses métadonnées (position GPS comprise) par le serveur.</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t("Choix de l'image")}>
            {product ? <Choice testID="f-photo-keep" label="Conserver l'image actuelle" selected={!fromLibrary && !photo && !removeAll} onPress={keep} /> : null}
            <Choice testID="f-photo-library" label="Choisir dans la bibliothèque" selected={!!fromLibrary} onPress={() => setPicking(true)} />
            <Choice testID="f-photo-none" label="Aucune image" selected={product ? removeAll : !fromLibrary && !photo} onPress={chooseNone} />
          </View>
          {fromLibrary ? (
            <View testID="photo-from-library" style={{ gap: spacing.xs, maxWidth: 220 }}>
              <ProductPhoto image={asProductImage(fromLibrary)} name={fromLibrary.title} variant="card" />
              <Text variant="small">{fromLibrary.title}</Text>
              <Text variant="caption" muted>{NATURE_OF_PHOTO[fromLibrary.representation]} · {fromLibrary.credit} · {fromLibrary.license}</Text>
            </View>
          ) : null}
          <ImageLibraryPicker visible={picking} onClose={() => setPicking(false)} onSelect={picked} />
          {preview ? (
            <View style={{ gap: spacing.sm }}>
              <View testID="photo-preview" style={{ width: 160, height: 120, borderRadius: 8, overflow: 'hidden', borderWidth: 1, borderColor: colors.border }}>
                <img src={preview} alt="Aperçu de la photographie choisie" style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
              </View>
              <Text variant="small" muted>{photo?.name} · {Math.round((photo?.size ?? 0) / 1024)} Ko</Text>
              <View style={{ gap: spacing.xs }}>
                <Text variant="small" muted>Ce que la photo représente</Text>
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
                  {REPRESENTATIONS.map((r) => <Choice key={r.id} testID={`f-photo-rep-${r.id}`} label={r.label} selected={representation === r.id} onPress={() => setRepresentation(r.id)} />)}
                </View>
                <Text variant="caption" muted>{REPRESENTATIONS.find((r) => r.id === representation)?.hint}</Text>
              </View>
              <TextField label="Description de l'image (accessibilité)" value={alt} onChangeText={setAlt} testID="f-photo-alt" />
              <TextField label="Crédit (auteur de la photo)" value={credit} onChangeText={setCredit} testID="f-photo-credit" />
              <TextField label="Licence ou droit d'usage" value={license} onChangeText={setLicense} testID="f-photo-license" />
              <TextField label="Source (facultatif)" value={photoSource} onChangeText={setPhotoSource} testID="f-photo-source" />
              <TextField label="Titre dans la bibliothèque (facultatif)" value={title} onChangeText={setTitle} testID="f-photo-title" />
              <TextField label="Fabricant (facultatif, si connu)" value={manufacturer} onChangeText={setManufacturer} testID="f-photo-manufacturer" />
              <TextField label="Modèle (facultatif, si connu)" value={model} onChangeText={setModel} testID="f-photo-model" />
              <Text variant="caption" muted>En important cette image, vous déclarez avoir le droit de l'utiliser.</Text>
              <View style={{ flexDirection: 'row', gap: spacing.md }}>
                <Button testID="f-photo-change" label="Changer d'image" variant="secondary" onPress={() => void choosePhoto()} />
                <Button testID="f-photo-clear" label="Retirer l'image" variant="ghost" onPress={clearPhoto} />
              </View>
            </View>
          ) : <Button testID="f-photo-choose" label="Importer une image" variant="secondary" onPress={() => void choosePhoto()} />}
        </View>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
        <Button testID="f-publish" label={publish ? 'Publié (visible des clients)' : 'Brouillon (invisible des clients)'} variant="secondary" selected={publish} onPress={() => setPublish((p) => !p)} />
      </View>
      {problems.length ? <Notice tone="danger" testID="form-problems">{problems.join(' · ')}</Notice> : null}
      {serverError ? <Notice tone="danger" testID="form-error">{describeError(serverError)}</Notice> : null}
      <View style={{ flexDirection: 'row', gap: spacing.md }}>
        <Button testID="f-save" label={product ? 'Enregistrer' : 'Créer'} loading={save.isPending} onPress={() => save.mutate()} />
        <Button label="Annuler" variant="ghost" onPress={onCancel} />
      </View>
    </Card>
  );
}

// ---- disponibilité (Stock) ---------------------------------------------------------------------------------------------------
function Stock({ a, loading, failed }: { a?: Availability; loading: boolean; failed: boolean }) {
  if (failed) return <Badge label="Stock indisponible" tone="neutral" />;
  if (loading || !a) return <Badge label="Stock…" tone="neutral" />;
  if (a.status === 'OUT_OF_STOCK') return <Badge testID="stock-out" label="Rupture" tone="danger" />;
  if (a.status === 'LOW') return <Badge testID="stock-low" label={`Faible : ${a.quantity_available}`} tone="warning" />;
  return <Badge testID="stock-in" label={`En stock : ${a.quantity_available}`} tone="success" />;
}

const statusBadges = (p: Product) => (
  <View style={{ flexDirection: 'row', gap: spacing.xs, flexWrap: 'wrap' }}>
    <Badge label={p.lifecycle === 'PUBLISHED' ? 'Publié' : 'Brouillon'} tone={p.lifecycle === 'PUBLISHED' ? 'success' : 'neutral'} />
    {p.status === 'INACTIVE' ? <Badge label="Archivé" tone="danger" /> : null}
    {p.isSynthetic ? <Badge label="Démonstration" tone="info" /> : null}
  </View>
);

/** Détail d'une référence : descripteurs, attributs propres à la catégorie, compatibilités avec leur source et leur état de validation, provenance des visuels. */
function Detail({ p }: { p: Product }) {
  const imgs = p.images;
  const ref = useReferentials();
  const api = useApi();
  const qc = useQueryClient();
  const canWrite = useAllowed('catalog.write');
  // Retrait d'une ASSOCIATION : l'image reste dans la bibliothèque et sur les autres produits qui l'utilisent.
  const removePhoto = useMutation({
    mutationFn: (imageId: string) => api.removeProductImage(p.productId, imageId),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['admin-products'] }); },
  });
  const removable = imgs.filter((i) => !i.isPlaceholder);
  return (
    <View testID={`detail-panel-${p.sku}`} style={{ gap: spacing.md, paddingTop: spacing.sm, borderTopWidth: 1, borderColor: colors.border }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg }}>
        <View style={{ flexGrow: 1, flexBasis: 260, gap: 2 }}>
          <Text variant="small" style={{ fontWeight: '700' }}>Identité</Text>
          <Text variant="small">Référence ReLoop : {p.sku} (n° {p.productId})</Text>
          <Text variant="small">Référence fabricant : {p.manufacturerRef ?? NOT_SET}</Text>
          <Text variant="small">Marque : {p.brand ?? NOT_SET}</Text>
          <Text variant="small">Secteur : {ref.sectorName(p.sector) ?? NOT_SET}</Text>
          <Text variant="small">Nature : {ref.natureName(p.nature) ?? NOT_SET}</Text>
          <Text variant="small">Famille d'équipement : {p.equipmentFamily ?? NOT_SET}</Text>
          <Text variant="small">État : {CONDITIONS.find(([id]) => id === p.condition)?.[1] ?? NOT_SET}</Text>
          <Text variant="small" muted>Créée {formatDateTime(p.createdAt)} · mise à jour {formatDateTime(p.updatedAt)} · version {p.version}</Text>
        </View>
        <View style={{ flexGrow: 1, flexBasis: 260, gap: 2 }}>
          <Text variant="small" style={{ fontWeight: '700' }}>Attributs — {ref.categoryName(p.category) ?? p.category}</Text>
          {(FIELDS[p.category] ?? []).map((f) => <Text key={f.key} variant="small">{f.label.split(' (')[0].split(',')[0]} : {attributeText(f, p.attributes[f.key])}</Text>)}
        </View>
        <View style={{ flexGrow: 1, flexBasis: 260, gap: 2 }}>
          <Text variant="small" style={{ fontWeight: '700' }}>Compatibilités</Text>
          {p.compatibility.length === 0 ? <Text variant="small">Aucune compatibilité documentée.</Text> : p.compatibility.map((c) => (
            <Text key={c.equipmentModel} variant="small">{c.equipmentModel} — {c.validated ? 'validée' : 'non validée'}{c.source ? ` (source : ${c.source})` : ' (source non renseignée)'}</Text>
          ))}
        </View>
      </View>
      <Text variant="caption" muted>
        {imgs.length === 0 ? 'Aucune photographie enregistrée : « Photo indisponible » est affiché.' : imgs.map((i) => `${i.isPlaceholder ? 'Illustration' : i.representation === 'family' ? 'Photo illustrative de la famille (ne montre pas la pièce vendue)' : i.representation === 'model' ? 'Photo du modèle' : i.representation === 'instance' ? "Photo de l'exemplaire" : 'Photographie'} — ${i.credit ?? i.source ?? 'source non renseignée'}${i.license ? ` (licence : ${i.license})` : ''}`).join(' · ')}
      </Text>
      {canWrite ? removable.map((i) => (
        <Button key={i.path} testID={`photo-remove-${p.sku}`} label="Retirer la photo de ce produit" variant="ghost" loading={removePhoto.isPending}
          accessibilityLabel={`Retirer la photographie de ${p.sku}`} onPress={() => removePhoto.mutate(imageIdOf(i))} />
      )) : null}
      {removePhoto.isError ? <Notice tone="danger" testID="photo-remove-error">{describeError(removePhoto.error)}</Notice> : null}
    </View>
  );
}

export default function CatalogPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const api = useApi();
  const qc = useQueryClient();
  useBreakpoint();
  const [avail, setAvail] = useState(0);   // largeur RÉELLEMENT disponible pour le contenu (barre latérale déduite) : le tableau exige ~1100 px, sinon des cartes
  const canRead = useAllowed('catalog.read');
  const canWrite = useAllowed('catalog.write');
  const params = useLocalSearchParams<{ q?: string; category?: string }>();
  const [search, setSearch] = useState(params.q ?? '');
  useEffect(() => { if (params.q !== undefined) { setSearch(params.q); setPage(1); } }, [params.q]);
  const ref = useReferentials(canRead);
  const asCategory = (value?: string) => (value && /^[A-Z][A-Z0-9_]{1,39}$/.test(value) ? value : undefined);
  const [category, setCategory] = useState<Category | undefined>(asCategory(params.category));
  useEffect(() => { if (params.category !== undefined) { setCategory(asCategory(params.category)); setPage(1); } }, [params.category]);
  const [sector, setSector] = useState<Sector | undefined>();
  const [status, setStatus] = useState<ProductStatus | undefined>();
  const [lifecycle, setLifecycle] = useState<Lifecycle | undefined>();
  const [sort, setSort] = useState<ProductSort>('NAME_ASC');
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Product | 'new' | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const activeFilters = (category ? 1 : 0) + (sector ? 1 : 0) + (status ? 1 : 0) + (lifecycle ? 1 : 0) + (sort !== 'NAME_ASC' ? 1 : 0) + (search.trim() ? 1 : 0);
  const reset = () => { setSearch(''); setCategory(undefined); setSector(undefined); setStatus(undefined); setLifecycle(undefined); setSort('NAME_ASC'); setPage(1); };
  const change = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(1); };

  const q = useQuery({
    queryKey: ['admin-products', search, category, sector, status, lifecycle, sort, page], enabled: canRead, placeholderData: (p) => p,
    queryFn: () => api.products({ filter: { search: search.trim() || undefined, category, sector, status, lifecycle }, sort, page, pageSize: 10 }),
  });
  const ids = (q.data?.items ?? []).map((p) => p.productId);
  const stock = useQuery({ queryKey: ['admin-availability', ids], enabled: canRead && ids.length > 0, queryFn: () => api.availability(ids), staleTime: 5_000, placeholderData: (p) => p });
  const byId = new Map((stock.data ?? []).map((a) => [a.product_id, a]));
  const archive = useMutation({
    mutationFn: (p: Product) => api.archiveProduct(p.productId, p.version),
    onSuccess: (p) => { setFlash(`${p.sku} archivé : il n'est plus proposé aux clients, son historique de commandes est conservé.`); void qc.invalidateQueries({ queryKey: ['admin-products'] }); },
  });
  const restore = useMutation({
    mutationFn: (p: Product) => api.restoreProduct(p.productId, p.version),
    onSuccess: (p) => { setFlash(`${p.sku} restauré : il est de nouveau actif${p.lifecycle === 'PUBLISHED' ? ' et visible au catalogue des clients' : ' (non publié : il reste invisible tant qu\'il n\'est pas publié)'}.`); void qc.invalidateQueries({ queryKey: ['admin-products'] }); },
  });
  const remove = useMutation({
    mutationFn: (p: Product) => api.deleteDraftProduct(p.productId),
    onSuccess: () => { setFlash('Brouillon supprimé.'); void qc.invalidateQueries({ queryKey: ['admin-products'] }); },
  });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.pageSize)) : 1;
  if (!canRead) return <View style={{ padding: spacing.lg }}><PageHeader title="Catalogue" /><NoRight what="Le catalogue est réservé au personnel autorisé." /></View>;

  const table = avail >= TABLE_MIN_WIDTH;
  const actions = (p: Product) => (
    <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
      <Button testID={`detail-${p.sku}`} label={open === p.sku ? 'Masquer' : 'Détail'} variant="ghost" accessibilityLabel={`${open === p.sku ? 'Masquer' : 'Afficher'} le détail de ${p.sku}`} onPress={() => setOpen(open === p.sku ? null : p.sku)} />
      {canWrite ? <Button testID={`edit-${p.sku}`} label="Modifier" variant="secondary" accessibilityLabel={`Modifier ${p.sku}`} onPress={() => { setFlash(null); setEditing(p); }} /> : null}
      {canWrite && p.status === 'ACTIVE' ? <Button testID={`archive-${p.sku}`} label="Archiver" variant="secondary" accessibilityLabel={`Archiver ${p.sku}`} loading={archive.isPending && archive.variables?.productId === p.productId} onPress={() => archive.mutate(p)} /> : null}
      {canWrite && p.status === 'INACTIVE' ? <Button testID={`restore-${p.sku}`} label="Restaurer" variant="secondary" accessibilityLabel={`Restaurer ${p.sku}`} loading={restore.isPending && restore.variables?.productId === p.productId} onPress={() => restore.mutate(p)} /> : null}
      {canWrite && p.lifecycle === 'DRAFT' ? <Button testID={`delete-${p.sku}`} label="Supprimer le brouillon" variant="ghost" accessibilityLabel={`Supprimer le brouillon ${p.sku}`} onPress={() => remove.mutate(p)} /> : null}
    </View>
  );
  const stockCell = (p: Product) => <Stock a={byId.get(p.productId)} loading={stock.isLoading} failed={stock.isError && !stock.data} />;
  const COL = { thumb: 64, sku: 150, name: 0, cat: 130, sector: 130, price: 90, stock: 120, status: 150 } as const;
  const header = (label: string, w: number | 'flex') => <View role="columnheader" style={w === 'flex' ? { flex: 1, minWidth: 140 } : { width: w }}><Text variant="caption" muted>{label}</Text></View>;

  return (
    <ScrollView onLayout={(e) => setAvail(e.nativeEvent.layout.width - 2 * spacing.lg)} style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1280, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Catalogue" subtitle={canWrite ? 'Tableau des produits : consultation et gestion des références (administrateur, gestionnaire catalogue).' : 'Lecture seule : votre rôle ne permet pas de modifier le catalogue.'}
        right={canWrite ? <Button testID="new-product" label="Nouveau produit" onPress={() => { setFlash(null); setEditing('new'); }} /> : undefined} />
      {flash ? <Notice tone="success" testID="catalog-flash">{flash}</Notice> : null}
      {archive.isError || remove.isError || restore.isError ? <Notice tone="danger" testID="catalog-action-error">{describeError(archive.error ?? remove.error ?? restore.error)}</Notice> : null}
      {editing && canWrite ? <ProductForm product={editing === 'new' ? undefined : editing} onCancel={() => setEditing(null)}
        onDone={(p, warning) => { setEditing(null); setFlash(warning ?? `${p.sku} enregistré (version ${p.version}).`); }} /> : null}

      <TextField label="Rechercher (nom, référence, description)" value={search} onChangeText={change(setSearch)} testID="catalog-search" />
      <CollapsibleFilters activeCount={activeFilters - (search.trim() ? 1 : 0)}>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par catégorie')}>
          <Choice testID="cat-all" label="Toutes catégories" selected={!category} onPress={() => change(setCategory)(undefined)} />
          {ref.categories.map((c) => <Choice key={c.code} testID={`cat-${c.code}`} label={c.label} selected={category === c.code} onPress={() => change(setCategory)(c.code)} />)}
        </View>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par secteur')}>
          <Choice testID="sector-all" label="Tous secteurs" selected={!sector} onPress={() => change(setSector)(undefined)} />
          {ref.sectors.map((s) => <Choice key={s.code} testID={`sector-${s.code}`} label={s.label} selected={sector === s.code} onPress={() => change(setSector)(s.code)} />)}
        </View>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par statut')}>
          <Choice testID="status-all" label="Tous statuts" selected={!status} onPress={() => change(setStatus)(undefined)} />
          <Choice testID="status-ACTIVE" label="Actifs" selected={status === 'ACTIVE'} onPress={() => change(setStatus)('ACTIVE')} />
          <Choice testID="status-INACTIVE" label="Archivés" selected={status === 'INACTIVE'} onPress={() => change(setStatus)('INACTIVE')} />
          <Choice testID="life-all" label="Tous états" selected={!lifecycle} onPress={() => change(setLifecycle)(undefined)} />
          <Choice testID="life-DRAFT" label="Brouillons" selected={lifecycle === 'DRAFT'} onPress={() => change(setLifecycle)('DRAFT')} />
          <Choice testID="life-PUBLISHED" label="Publiés" selected={lifecycle === 'PUBLISHED'} onPress={() => change(setLifecycle)('PUBLISHED')} />
        </View>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, alignItems: 'center' }} accessibilityRole="toolbar" accessibilityLabel={t('Trier')}>
          <Text variant="small" muted>Trier :</Text>
          {SORTS.map((s) => <Button key={s.id} testID={`csort-${s.id}`} label={s.label} variant={sort === s.id ? 'primary' : 'ghost'} selected={sort === s.id} onPress={() => change(setSort)(s.id)} />)}
          <Button testID="catalog-reset" label={activeFilters > 0 ? `Réinitialiser (${activeFilters})` : 'Réinitialiser'} variant="secondary" disabled={activeFilters === 0} onPress={reset} />
        </View>
      </CollapsibleFilters>

      {q.isLoading ? <LoadingList testID="catalog-loading" /> : q.isError ? <ErrorState testID="catalog-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
        : q.data?.items.length === 0 ? <EmptyState testID="catalog-empty" title="Aucun produit" hint="Aucun produit ne correspond à ces filtres." action={activeFilters > 0 ? <Button testID="catalog-empty-reset" label="Réinitialiser les filtres" variant="secondary" onPress={reset} /> : undefined} /> : (
        <View style={{ gap: spacing.sm }}>
          <Text variant="small" muted testID="catalog-count" accessibilityLiveRegion="polite">{`${q.data?.total} produit${(q.data?.total ?? 0) > 1 ? 's' : ''} · page ${page} sur ${pages}`}</Text>
          <Text variant="caption" muted testID="stock-context">{stock.isError && !stock.data ? 'Disponibilité : service Stock injoignable pour le moment.' : `Disponibilité lue auprès du service Stock${stock.dataUpdatedAt ? ` à ${new Date(stock.dataUpdatedAt).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}` : ''} (quantités disponibles = physiques − réservées).`}</Text>
          {table ? (
            <View role="table" accessibilityLabel={t('Tableau des produits')} testID="products-table" style={{ gap: spacing.xs }}>
              <View role="row" style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md, paddingHorizontal: spacing.md }}>
                <View role="columnheader" style={{ width: COL.thumb }} />{header('Référence', COL.sku)}{header('Nom', 'flex')}{header('Catégorie', COL.cat)}{header('Secteur', COL.sector)}{header('Prix HT', COL.price)}{header('Disponibilité', COL.stock)}{header('Statut', COL.status)}
              </View>
              {q.data?.items.map((p) => (
                <Card key={p.productId} testID={`prow-${p.sku}`} style={{ gap: spacing.sm, padding: spacing.md }}>
                  <View role="row" style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md }}>
                    <View role="cell" style={{ width: COL.thumb }}><ProductPhoto image={p.images.find((i) => !i.isPlaceholder) ?? null} name={p.name} variant="thumb" /></View>
                    <View role="cell" style={{ width: COL.sku }}><Text variant="small" style={{ fontWeight: '700' }}>{p.sku}</Text><Text variant="caption" muted>{p.manufacturerRef ? `Fab. ${p.manufacturerRef}` : `n° ${p.productId}`}</Text></View>
                    <View role="cell" style={{ flex: 1, minWidth: 140 }}><Text variant="small" numberOfLines={2}>{p.name}</Text><Text variant="caption" muted numberOfLines={1}>{p.brand ?? NOT_SET}</Text></View>
                    <View role="cell" style={{ width: COL.cat }}><Text variant="small">{ref.categoryName(p.category) ?? p.category}</Text></View>
                    <View role="cell" style={{ width: COL.sector }}><Text variant="small">{ref.sectorName(p.sector) ?? NOT_SET}</Text></View>
                    <View role="cell" style={{ width: COL.price }}><Text variant="small" style={{ fontWeight: '700', fontVariant: ['tabular-nums'] }}>{formatMoney(p.priceCents, p.currency)}</Text></View>
                    <View role="cell" style={{ width: COL.stock }}>{stockCell(p)}</View>
                    <View role="cell" style={{ width: COL.status }}>{statusBadges(p)}</View>
                  </View>
                  <View role="row"><View role="cell">{actions(p)}</View></View>
                  {open === p.sku ? <View role="row"><View role="cell"><Detail p={p} /></View></View> : null}
                </Card>
              ))}
            </View>
          ) : q.data?.items.map((p) => (
            <Card key={p.productId} testID={`prow-${p.sku}`} style={{ gap: spacing.xs }}>
              <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center' }}>
                <View style={{ width: 72 }}><ProductPhoto image={p.images.find((i) => !i.isPlaceholder) ?? null} name={p.name} variant="thumb" /></View>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Text variant="heading" numberOfLines={2}>{p.name}</Text>
                  <Text variant="small" muted>{p.sku} · {ref.categoryName(p.category) ?? p.category}</Text>
                </View>
              </View>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap', alignItems: 'center' }}>
                <Text variant="heading">{formatMoney(p.priceCents, p.currency)}</Text>
                {stockCell(p)}
              </View>
              <Text variant="small" muted>{ref.sectorName(p.sector) ?? NOT_SET} · {p.brand ?? NOT_SET} · mis à jour {formatDateTime(p.updatedAt)}</Text>
              {statusBadges(p)}
              {actions(p)}
              {open === p.sku ? <Detail p={p} /> : null}
            </Card>
          ))}
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
            <Button testID="cpage-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((n) => n - 1)} />
            <Text variant="small" muted>Page {page} / {pages}</Text>
            <Button testID="cpage-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((n) => n + 1)} />
          </View>
        </View>
      )}
    </ScrollView>
  );
}
