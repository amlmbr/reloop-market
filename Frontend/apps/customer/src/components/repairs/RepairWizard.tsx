/**
 * Formulaire « Nouvelle demande » en trois étapes (Équipement → Pièces → Détails), d'après les maquettes.
 * Un seul état (`draft`) vit ici : Retour / Continuer / les pastilles d'étape ne perdent jamais la saisie. La soumission réutilise POST /v1/repairs
 * (clé d'idempotence stable par demande) ; un refus du serveur ramène à l'étape et au champ concernés (`fieldFromServerError`).
 * Bureau : récapitulatif à droite. Téléphone / tablette : récapitulatif replié dans une feuille ; boutons collés au bas de l'écran (sticky, web), au-dessus de la navigation.
 */
import React, { useEffect, useRef, useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, View, useWindowDimensions, type ViewStyle } from 'react-native';
import { router } from 'expo-router';
import * as Crypto from 'expo-crypto';
import Animated, { FadeInLeft, FadeInRight, Easing, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withTiming } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { AccessibleDialog, LoadingList, Notice, Text, Unavailable, useBreakpoint, t } from '@reloop/ui';
import { categoryLabel, motion, radii, spacing, typography } from '@reloop/design-tokens';
import { useApi } from '../../api/ApiProvider';
import { CategoryImage, Chip, FieldError, Grid, GradientBackdrop, JadeButton, JadeField, MachineImage, SECTOR_ICON, SelectableCard, StepNav, isKeyboardFocus, serif } from './parts';
import { RequestSummary, countLabel } from './RequestSummary';
import { useReferentials } from '../../services/referentials';
import { DOC_KINDS, DOC_KIND_LABEL, MAX_DOCS, URGENCIES, URGENCY_LABEL, docProblem, type DocKind, type DocRef } from '../../services/repairsRules';
import { CATEGORIES, MAX_EXTRA, MAX_SERIAL, MAX_SYMPTOM, buildPayload, emptyDraft, fieldFromServerError, selectMain, toggleExtra, validate, type Category, type Draft, type Field, type Problem, type Step } from '../../services/repairsRules';
import { jade } from './theme';

const web = Platform.OS === 'web';
const sticky = (o: Record<string, string | number>) => (web ? (o as unknown as ViewStyle) : null);
const WIDE_FROM = 860;   // largeur utile (px) à partir de laquelle le récapitulatif passe à droite du formulaire

type FocusTarget = Field | 'heading';
const cardStyle = (pad: number): ViewStyle => ({ backgroundColor: jade.surface, borderRadius: radii.xl, borderWidth: 1, borderColor: jade.line, padding: pad, gap: spacing.lg });

function StepTitle({ title, hint, refSet, testID }: { title: string; hint?: string; refSet: (r: unknown) => void; testID?: string }) {
  return (
    <View style={{ gap: spacing.xs }}>
      <Text testID={testID} ref={refSet as never} accessibilityRole="header" {...(web ? ({ tabIndex: -1 } as object) : {})} style={[{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xxl, lineHeight: 34 }, web ? ({ outlineStyle: 'none' } as object) : null]}>{title}</Text>
      {hint ? <Text muted>{hint}</Text> : null}
    </View>
  );
}

/** Barre de recherche indéterminée, liée à la requête réelle : visible tant que POST /v1/repairs n'a pas répondu. */
function SearchingPanel() {
  const reduce = useReducedMotion();
  const x = useSharedValue(0);
  useEffect(() => { if (!reduce) x.value = withRepeat(withTiming(1, { duration: 1100, easing: Easing.inOut(Easing.ease) }), -1, true); }, [reduce, x]);
  const bar = useAnimatedStyle(() => ({ left: `${x.value * 60}%` }));
  return (
    <View testID="rf-searching" accessibilityRole="progressbar" accessibilityLabel={t('Recherche de pièces en cours')} accessibilityLiveRegion="polite" {...(web ? ({ 'aria-busy': true } as object) : {})}
      style={{ backgroundColor: jade.jadeSoft, borderRadius: radii.lg, padding: spacing.lg, gap: spacing.sm }}>
      <Text style={{ color: jade.jadeDark, fontWeight: typography.weight.bold }}>Recherche en cours…</Text>
      <Text variant="small" muted>Nous interrogeons le catalogue et le stock contrôlé pour la pièce principale. Ne fermez pas la page.</Text>
      <View style={{ height: 6, borderRadius: 3, backgroundColor: '#C6DFD0', overflow: 'hidden' }}>
        <Animated.View style={[{ position: 'absolute', top: 0, bottom: 0, width: reduce ? '100%' : '40%', borderRadius: 3, backgroundColor: jade.jade }, bar]} />
      </View>
    </View>
  );
}

/** Références de documents (photo, notice, devis…) : un nom et un lien https facultatif. AUCUN fichier n'est téléversé ni lu : c'est une référence que l'atelier consultera. */
function DocumentsEditor({ docs, busy, problem, onChange }: { docs: DocRef[]; busy: boolean; problem?: string; onChange: (d: DocRef[]) => void }) {
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [kind, setKind] = useState<DocKind>('PHOTO');
  const draftDoc: DocRef = { name, kind, url };
  const why = name || url ? docProblem(draftDoc) : null;
  const add = () => { if (!name.trim() || why || docs.length >= MAX_DOCS) return; onChange([...docs, { name: name.trim(), kind, url: url.trim() }]); setName(''); setUrl(''); };
  return (
    <View testID="rf-docs" style={{ gap: spacing.sm }}>
      <Text variant="small" style={{ fontWeight: typography.weight.medium }}>Documents (facultatif, {MAX_DOCS} au plus)</Text>
      <Text variant="caption" muted>Indiquez le nom et, si vous en avez un, le lien https du document : aucun fichier n’est envoyé.</Text>
      {docs.map((d, i) => <Chip key={`${d.name}-${i}`} testID={`rf-doc-${i}`} label={`${DOC_KIND_LABEL[d.kind]} : ${d.name}`} onRemove={() => onChange(docs.filter((_, j) => j !== i))} />)}
      {docs.length < MAX_DOCS ? (
        <View style={{ gap: spacing.sm }}>
          <View accessibilityRole="radiogroup" accessibilityLabel={t('Type de document')} style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
            {DOC_KINDS.map((k) => <JadeButton key={k} testID={`rf-doc-kind-${k}`} variant={kind === k ? 'solid' : 'outline'} label={DOC_KIND_LABEL[k]} disabled={busy} onPress={() => setKind(k)} />)}
          </View>
          <JadeField label="Nom du document" testID="rf-doc-name" value={name} maxLength={120} editable={!busy} onChangeText={setName} />
          <JadeField label="Lien https (facultatif)" testID="rf-doc-url" value={url} maxLength={500} autoCapitalize="none" keyboardType="url" editable={!busy} onChangeText={setUrl} />
          <FieldError testID="rf-error-doc">{why}</FieldError>
          <JadeButton testID="rf-doc-add" variant="outline" icon="add" label="Ajouter ce document" disabled={busy || !name.trim() || !!why} onPress={add} />
        </View>
      ) : null}
      <FieldError testID="rf-error-documents">{problem}</FieldError>
    </View>
  );
}

export function RepairWizard({ enabled, onModelChange, prefill }: { enabled: boolean; onModelChange?: (model: string | null) => void; prefill?: Partial<Draft> }) {
  const api = useApi();
  const qc = useQueryClient();
  const bp = useBreakpoint();
  const insets = useSafeAreaInsets();
  const reduce = useReducedMotion();
  const { width: winW } = useWindowDimensions();
  const key = useRef(`repair-${Crypto.randomUUID()}`);   // stable pour CETTE demande : un double clic ou une nouvelle tentative ne crée jamais de doublon
  const dir = useRef(1);
  const refs = useRef<Partial<Record<FocusTarget, { focus?: () => void } | null>>>({});
  const [draft, setDraft] = useState<Draft>(() => ({ ...emptyDraft(), ...(prefill ?? {}) }));
  const [step, setStep] = useState<Step>(1);
  const [problems, setProblems] = useState<Problem[]>([]);
  const [serverError, setServerError] = useState<unknown>(null);
  const [hint, setHint] = useState<string | null>(null);
  const [picker, setPicker] = useState(false);
  const [sheet, setSheet] = useState(false);
  const [focusTarget, setFocusTarget] = useState<FocusTarget | null>(null);
  const [cw, setCw] = useState(0);

  const { allSectors, sectorName } = useReferentials();
  const models = useQuery({ queryKey: ['equipment-models'], enabled, queryFn: () => api.equipmentModels() });
  const chosen = models.data?.find((m) => m.model === draft.model);

  const create = useMutation({
    mutationFn: () => api.createRepair(buildPayload(draft), key.current),
    onSuccess: (r) => {
      key.current = `repair-${Crypto.randomUUID()}`;
      setDraft((d) => emptyDraft(d.model)); setStep(1); setProblems([]); setPicker(false); setServerError(null);
      void qc.invalidateQueries({ queryKey: ['repairs'] });
      void qc.invalidateQueries({ queryKey: ['part-recs'] });   // une nouvelle demande enrichit l'historique : le rail « Pour votre atelier » doit être recalculé
      router.push({ pathname: '/repairs/[id]', params: { id: r.id } });
    },
    onError: (err) => {
      const p = err instanceof ApiError ? fieldFromServerError(err.status, err.code, err.message) : null;
      if (p) { setProblems([p]); setServerError(null); dir.current = p.step > step ? 1 : -1; setStep(p.step); setFocusTarget(p.field); }
      else setServerError(err);
    },
  });
  const busy = create.isPending;

  // Focus : après un changement d'étape ou une erreur, il va au titre de l'étape ou au champ à corriger (jamais au chargement initial).
  useEffect(() => {
    if (!focusTarget) return undefined;
    // Nouvelles tentatives seulement si le focus est resté sur l'ancien contrôle (touche Entrée relâchée sur le bouton « Continuer ») : jamais si l'utilisateur est déjà ailleurs.
    const before = web ? document.activeElement : null;
    const go = (retry: boolean) => { if (!retry || !web || document.activeElement === before) refs.current[focusTarget]?.focus?.(); };
    const timers = [setTimeout(() => go(false), 40), setTimeout(() => go(true), 160), setTimeout(() => { go(true); setFocusTarget(null); }, 320)];
    return () => timers.forEach(clearTimeout);
  }, [focusTarget, step]);

  // Feuille de récapitulatif (web) : le focus entre dans la feuille à l'ouverture et revient au bouton déclencheur à la fermeture (le natif gère le focus du Modal).
  const wasSheet = useRef(false);
  useEffect(() => {
    if (!web) return undefined;
    if (sheet) {
      const t = setTimeout(() => (document.querySelector('[data-testid="rf-summary-sheet-close"]') as HTMLElement | null)?.focus(), 60);
      wasSheet.current = true;
      return () => clearTimeout(t);
    }
    if (wasSheet.current) { wasSheet.current = false; setTimeout(() => (document.querySelector('[data-testid="rf-summary-toggle"]') as HTMLElement | null)?.focus(), 0); }
    return undefined;
  }, [sheet]);

  const wide = (cw || winW - (bp === 'desktop' ? 248 : bp === 'tablet' ? 72 : 0) - 2 * spacing.lg) >= WIDE_FROM;
  const stacked = (cw || winW) < 520;   // téléphone : image au-dessus du nom (la ligne image | nom serait trop étroite à deux colonnes)
  const stepProblems = problems.filter((p) => p.step === step);

  const update = (patch: Partial<Draft>, clear: Field[]) => { setDraft((d) => ({ ...d, ...patch })); setProblems((p) => p.filter((x) => !clear.includes(x.field))); setServerError(null); };
  const go = (s: Step) => { dir.current = s > step ? 1 : -1; setProblems([]); setHint(null); setStep(s); setFocusTarget('heading'); };
  const canGo = (n: Step) => n < step || (n > step && validate(draft, (n - 1) as Step).length === 0);
  const next = () => {
    const p = validate(draft, step).filter((x) => x.step === step);
    if (p.length) { setProblems(p); setFocusTarget(p[0].field); return; }
    go((step + 1) as Step);
  };
  const submit = () => {
    const p = validate(draft);
    if (p.length) { setProblems(p); dir.current = p[0].step > step ? 1 : -1; setStep(p[0].step); setFocusTarget(p[0].field); return; }
    setProblems([]); setServerError(null);
    create.mutate();
  };

  const pickModel = (m: string) => { update({ model: m }, ['model']); onModelChange?.(m); };
  const pickMain = (c: Category | null) => { update(selectMain(draft, c), ['category', 'extra']); setHint(null); if (c === null) setPicker(false); };
  const pickExtra = (c: Category) => { const r = toggleExtra(draft, c); setHint(r.refused ?? null); if (!r.refused) update({ extra: r.extra }, ['extra']); };

  const cols = (n: number) => (cw && cw < 360 ? 1 : n);
  const setRef = (...names: FocusTarget[]) => (r: unknown) => { for (const n of names) refs.current[n] = r as never; };
  const full = draft.extra.length >= MAX_EXTRA;
  const others = CATEGORIES.filter((c) => c !== draft.category);

  // ---- contenu des étapes -------------------------------------------------------------------------------------------------
  const listed = (models.data ?? []).filter((m) => !draft.sector || ((m as { sectors?: string[] }).sectors ?? []).includes(draft.sector));
  const isListed = (models.data ?? []).some((m) => m.model === draft.model);
  const step1 = (
    <View style={{ gap: spacing.lg }}>
      <StepTitle testID="rf-title-1" title="Votre équipement" hint="Quel type d'équipement faut-il réparer ? Choisissez le secteur, puis le modèle, ou décrivez le vôtre." refSet={setRef('heading', 'model')} />
      <View testID="rf-sector" style={{ gap: spacing.xs }}>
        <Text variant="small" style={{ fontWeight: '700' }}>1. Secteur de l'équipement (automobile, aéronautique, ferroviaire, industrie…)</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="radiogroup" accessibilityLabel={t("Secteur de l'équipement")}>
          {allSectors.map((s) => (
            <JadeButton key={s.code} testID={`rf-sector-${s.code}`} label={sectorName(s.code) ?? s.code} variant={draft.sector === s.code ? 'solid' : 'outline'} disabled={busy}
              icon={SECTOR_ICON[s.code]} onPress={() => update({ sector: draft.sector === s.code ? null : s.code }, [])} />
          ))}
        </View>
      </View>
      <Text variant="small" style={{ fontWeight: '700' }}>2. Modèle de l'équipement</Text>
      {models.isLoading ? <LoadingList rows={1} /> : models.isError ? (
        <View style={{ gap: spacing.sm }}>
          <Unavailable testID="models-unavailable" what="Liste des modèles" why={describeError(models.error)} />
          <JadeButton label="Réessayer" variant="outline" onPress={() => void models.refetch()} />
        </View>
      ) : listed.length === 0 ? <Text muted testID="models-empty">{draft.sector ? 'Aucun modèle n\'est documenté pour ce secteur : décrivez votre équipement ci-dessous.' : 'Aucun modèle n\'est documenté dans le catalogue pour le moment : décrivez votre équipement ci-dessous.'}</Text> : (
        <View accessibilityRole="radiogroup" accessibilityLabel={t("Modèle de l'équipement")}>
          <Grid columns={cols(stacked ? 1 : 2)}>
            {listed.map((m, i) => (
              <SelectableCard key={m.model} testID={`rf-model-${i}`} role="radio" accessibilityLabel={t(`Modèle ${m.model}`)} label={m.model} disabled={busy}
                sublabel={`${m.products} référence${m.products > 1 ? 's' : ''} compatible${m.products > 1 ? 's' : ''}${m.validated ? ` · ${m.validated} validée${m.validated > 1 ? 's' : ''}` : ''}`}
                media={<MachineImage width={stacked ? 72 : 96} sector={(m as { sectors?: string[] }).sectors?.[0] ?? draft.sector} model={m.model} />} selected={draft.model === m.model} onPress={() => pickModel(m.model)} />
            ))}
          </Grid>
        </View>
      )}
      <JadeField inputRef={setRef('model')} label="Autre équipement, ou modèle absent de la liste (facultatif si vous avez choisi un modèle ci-dessus) : type et modèle" testID="rf-free-model"
        value={isListed ? '' : (draft.model ?? '')} maxLength={80} editable={!busy} onChangeText={(v) => { update({ model: v.trim() ? v : null }, ['model']); onModelChange?.(v.trim() ? v : null); }} />
      <JadeField inputRef={setRef('serial')} label="Numéro de série (facultatif)" testID="rf-serial" value={draft.serial} maxLength={MAX_SERIAL} editable={!busy}
        onChangeText={(t) => update({ serial: t }, ['serial'])} />
    </View>
  );

  const step2 = (
    <View style={{ gap: spacing.xl }}>
      <View style={{ gap: spacing.lg }}>
        <StepTitle testID="rf-title-2" title="Pièce principale" hint="La pièce à remplacer en priorité. Choisissez « Peu importe » pour une demande simple, sans catégorie précise." refSet={setRef('heading', 'category')} />
        <View accessibilityRole="radiogroup" accessibilityLabel={t('Catégorie de la pièce principale')}>
          <Grid columns={cols(2)}>
            {[...CATEGORIES.map((c) => (
              <SelectableCard key={c} testID={`rf-category-${c}`} role="radio" label={categoryLabel[c] ?? c} stacked={stacked} disabled={busy}
                media={<CategoryImage category={c} size={stacked ? 84 : 76} />} selected={draft.category === c} onPress={() => pickMain(c)} />
            )),
              <SelectableCard key="any" testID="rf-category-any" role="radio" label="Peu importe" sublabel="Toutes catégories" stacked={stacked} disabled={busy}
                media={<View style={{ width: stacked ? 84 : 76, height: stacked ? 69 : 62, alignItems: 'center', justifyContent: 'center' }}><Ionicons name="apps-outline" size={34} color={jade.jadeDark} /></View>}
                selected={draft.category === null} onPress={() => pickMain(null)} />]}
          </Grid>
        </View>
        <FieldError testID="rf-error-category">{stepProblems.find((p) => p.field === 'category')?.message}</FieldError>
      </View>

      <View style={{ height: 1, backgroundColor: jade.line }} />

      {draft.category ? (
        <View testID="rf-extra" style={{ gap: spacing.md }}>
          <View style={{ flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between', flexWrap: 'wrap', gap: spacing.sm }}>
            <Text ref={setRef('extra') as never} accessibilityRole="header" {...(web ? ({ tabIndex: -1 } as object) : {})} style={[{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xl }, web ? ({ outlineStyle: 'none' } as object) : null]}>Pièces complémentaires</Text>
            <Text variant="small" muted testID="rf-extra-limit">Jusqu’à {MAX_EXTRA} catégories · <Text variant="small" testID="rf-extra-count" style={{ fontWeight: typography.weight.bold }}>{draft.extra.length} sur {MAX_EXTRA}</Text></Text>
          </View>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.sm }}>
            {draft.extra.map((c) => <Chip key={c} testID={`rf-chip-${c}`} label={categoryLabel[c] ?? c} onRemove={() => pickExtra(c)} />)}
            <JadeButton testID="rf-extra-add" variant="outline" icon={picker ? 'chevron-up' : 'add'} label={picker ? 'Terminé' : 'Ajouter'} accessibilityLabel={t(picker ? 'Fermer la liste des pièces complémentaires' : 'Ajouter une pièce complémentaire')}
              disabled={full && !picker || busy} onPress={() => setPicker((o) => !o)} style={{ minHeight: 44 }} />
          </View>
          {picker ? (
            <View testID="rf-extra-picker" role="group" accessibilityLabel={t('Catégories complémentaires disponibles')}>
              <Grid columns={cols(2)} gap={spacing.sm}>
                {others.map((c) => (
                  <SelectableCard key={c} testID={`rf-extra-${c}`} role="checkbox" compact label={categoryLabel[c] ?? c} accessibilityLabel={t(`Pièce complémentaire ${categoryLabel[c] ?? c}`)}
                    selected={draft.extra.includes(c)} disabled={busy || (full && !draft.extra.includes(c))} onPress={() => pickExtra(c)} />
                ))}
              </Grid>
            </View>
          ) : null}
          {full ? <Text variant="small" testID="rf-extra-full" style={{ color: jade.jadeDark }}>Limite atteinte : retirez une catégorie pour en ajouter une autre.</Text> : null}
          {hint ? <Text variant="small" testID="rf-extra-hint" accessibilityRole="alert" accessibilityLiveRegion="polite" style={{ color: jade.danger }}>{hint}</Text> : null}
          <FieldError testID="rf-error-extra">{stepProblems.find((p) => p.field === 'extra')?.message}</FieldError>
          <Text variant="caption" muted>Ces pièces servent à préparer les achats de l'atelier : la recherche et la réservation automatiques portent sur la pièce principale.</Text>
        </View>
      ) : (
        <View style={{ gap: spacing.xs }}>
          <Text ref={setRef('extra') as never} accessibilityRole="header" {...(web ? ({ tabIndex: -1 } as object) : {})} style={[{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xl, color: jade.inkMuted }, web ? ({ outlineStyle: 'none' } as object) : null]}>Pièces complémentaires</Text>
          <Text testID="rf-extra-locked" muted>Choisissez d’abord une pièce principale pour ajouter jusqu’à {MAX_EXTRA} catégories complémentaires.</Text>
          <FieldError testID="rf-error-extra">{stepProblems.find((p) => p.field === 'extra')?.message}</FieldError>
        </View>
      )}
    </View>
  );

  const step3 = (
    <View style={{ gap: spacing.lg }}>
      <StepTitle testID="rf-title-3" title="Détails de la panne" hint="Décrivez ce que vous constatez ; le budget est facultatif." refSet={setRef('heading') } />
      <JadeField inputRef={setRef('symptom')} label="Description de la panne" testID="rf-symptom" value={draft.symptom} multiline numberOfLines={4} maxLength={MAX_SYMPTOM} editable={!busy}
        invalid={stepProblems.some((p) => p.field === 'symptom')} style={{ minHeight: 112, textAlignVertical: 'top' }} onChangeText={(t) => update({ symptom: t }, ['symptom'])} />
      <JadeField inputRef={setRef('budget')} label="Budget maximum en € (facultatif)" testID="rf-budget" value={draft.budget} keyboardType="decimal-pad" editable={!busy}
        invalid={stepProblems.some((p) => p.field === 'budget')} onChangeText={(t) => update({ budget: t }, ['budget'])} />
      <JadeField inputRef={setRef('quantity')} label="Quantité de chaque pièce" testID="rf-quantity" value={draft.quantity} keyboardType="number-pad" editable={!busy}
        invalid={stepProblems.some((p) => p.field === 'quantity')} onChangeText={(t) => update({ quantity: t }, ['quantity'])} />
      <FieldError testID="rf-error-quantity">{stepProblems.find((p) => p.field === 'quantity')?.message}</FieldError>
      <View style={{ gap: spacing.xs }}>
        <Text variant="small" style={{ fontWeight: typography.weight.medium }}>Urgence</Text>
        <View accessibilityRole="radiogroup" accessibilityLabel={t('Urgence')} style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
          {URGENCIES.map((u) => (
            <JadeButton key={u} testID={`rf-urgency-${u}`} variant={draft.urgency === u ? 'solid' : 'outline'} label={URGENCY_LABEL[u]} disabled={busy} accessibilityLabel={t(`Urgence : ${URGENCY_LABEL[u]}${draft.urgency === u ? ' (choisie)' : ''}`)}
              onPress={() => update({ urgency: u }, [])} />
          ))}
        </View>
      </View>
      <JadeField inputRef={setRef('dueDate')} label="Échéance souhaitée, AAAA-MM-JJ (facultatif)" testID="rf-due" value={draft.dueDate} keyboardType="numbers-and-punctuation" placeholder={t('2026-12-31')} editable={!busy}
        invalid={stepProblems.some((p) => p.field === 'dueDate')} onChangeText={(t) => update({ dueDate: t }, ['dueDate'])} />
      <FieldError testID="rf-error-dueDate">{stepProblems.find((p) => p.field === 'dueDate')?.message}</FieldError>
      <DocumentsEditor docs={draft.docs} busy={busy} problem={stepProblems.find((p) => p.field === 'documents')?.message} onChange={(docs) => update({ docs }, ['documents'])} />
      {!wide ? (
        <View testID="rf-recap" style={{ gap: spacing.sm, backgroundColor: jade.ivory, borderRadius: radii.lg, borderWidth: 1, borderColor: jade.line, padding: spacing.lg }}>
          <Text accessibilityRole="header" style={{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xl }}>Récapitulatif</Text>
          <RequestSummary draft={draft} detail testID="rf-recap-summary" />
        </View>
      ) : null}
      {busy ? <SearchingPanel /> : null}
    </View>
  );

  // ---- barre d'actions -----------------------------------------------------------------------------------------------------
  const phone = bp === 'phone';
  const actions = (
    <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center', justifyContent: wide ? 'space-between' : 'flex-start' }}>
      {step > 1 ? <JadeButton testID="rf-back" variant="outline" icon="arrow-back" label="Retour" disabled={busy} onPress={() => go((step - 1) as Step)} style={wide ? undefined : { paddingHorizontal: spacing.md }} /> : <View />}
      {step < 3
        ? <JadeButton testID="rf-next" label="Continuer" iconRight="arrow-forward" onPress={next} style={wide ? undefined : { flex: 1, paddingHorizontal: spacing.md }} />
        : <JadeButton testID="rf-submit" label="Rechercher des pièces" icon="search" loading={busy} onPress={submit} style={wide ? undefined : { flex: 1, paddingHorizontal: spacing.md }} />}
    </View>
  );
  const footer = wide ? <View style={{ paddingTop: spacing.xs }}>{actions}</View> : (
    <View testID="rf-footer" style={[{ gap: spacing.sm, paddingTop: spacing.md, paddingBottom: phone ? spacing.md : Math.max(insets.bottom, spacing.md), paddingHorizontal: Math.max(spacing.lg, insets.left), marginHorizontal: -spacing.lg, backgroundColor: jade.ivory, borderTopWidth: 1, borderColor: jade.line, zIndex: 5 },
      sticky({ position: 'sticky', bottom: 0 })]}>
      <SummaryBar draft={draft} open={sheet} onPress={() => setSheet(true)} />
      {actions}
    </View>
  );

  const showError = serverError && !busy;
  return (
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} testID="repair-form" style={{ gap: spacing.lg }} onLayout={(e) => setCw(e.nativeEvent.layout.width)}>
      <Header />
      <StepNav step={step} canGo={canGo} onGo={go} />
      <View style={{ flexDirection: wide ? 'row' : 'column', gap: spacing.lg, alignItems: 'flex-start' }}>
        <View style={{ flex: wide ? 1 : undefined, width: wide ? undefined : '100%', gap: spacing.lg }}>
          <View style={cardStyle(phone ? spacing.md + 2 : spacing.xl)}>
            {stepProblems.length ? <Notice tone="danger" testID="rf-problems">{stepProblems.map((p) => p.message).join(' ')}</Notice> : null}
            <Animated.View key={step} entering={reduce ? undefined : (dir.current >= 0 ? FadeInRight : FadeInLeft).duration(motion.page)} testID={`rf-step-panel-${step}`}>
              {step === 1 ? step1 : step === 2 ? step2 : step3}
            </Animated.View>
            {showError ? <Notice tone="danger" testID="rf-error">{describeError(serverError)}</Notice> : null}
          </View>
          {footer}
        </View>
        {wide ? (
          <View testID="rf-side" style={[cardStyle(spacing.xl), { width: 340, flexShrink: 0 }, sticky({ position: 'sticky', top: spacing.lg })]}>
            <Text style={{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xxl }} accessibilityRole="header">Votre demande</Text>
            <RequestSummary draft={draft} detail={step === 3} />
          </View>
        ) : null}
      </View>
      <AccessibleDialog visible={sheet && !wide} onClose={() => setSheet(false)} title="Votre demande" testID="rf-summary-sheet" accent={jade.jade}>
        <RequestSummary draft={draft} detail testID="rf-sheet-summary" />
      </AccessibleDialog>
    </KeyboardAvoidingView>
  );
}

/** Barre repliée « Votre demande · N catégories » (téléphone / tablette) ; ouvre la feuille de récapitulatif. */
function SummaryBar({ draft, open, onPress }: { draft: Draft; open: boolean; onPress: () => void }) {
  const [focus, setFocus] = useState(false);
  return (
    <Pressable testID="rf-summary-toggle" accessibilityRole="button" accessibilityLabel={t(`Votre demande, ${countLabel(draft)}. Afficher le récapitulatif`)} aria-expanded={open} {...(web ? ({ 'aria-haspopup': 'dialog' } as object) : {})}
      onPress={onPress} onFocus={() => setFocus(isKeyboardFocus())} onBlur={() => setFocus(false)}
      style={[{ minHeight: 48, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: spacing.lg, borderRadius: radii.md + 2, backgroundColor: jade.surface, borderWidth: 1, borderColor: jade.line },
        web ? ({ cursor: 'pointer', ...(focus ? { outlineStyle: 'solid', outlineWidth: 3, outlineColor: jade.focus, outlineOffset: 2 } : {}) } as unknown as ViewStyle) : null]}>
      <Text style={{ fontWeight: typography.weight.bold }}>Votre demande <Text muted>· {countLabel(draft)}</Text></Text>
      <Ionicons name="chevron-up" size={20} color={jade.ink} />
    </Pressable>
  );
}

function Header() {
  const { width } = useWindowDimensions();
  return (
    <View style={{ borderRadius: radii.xl, overflow: 'hidden', borderWidth: 1, borderColor: jade.line, minHeight: width < 620 ? 108 : 168, justifyContent: 'center', paddingVertical: spacing.xl, paddingHorizontal: width < 620 ? spacing.lg : spacing.xxl }}>
      <GradientBackdrop />
      {width >= 620 ? <View aria-hidden style={{ position: 'absolute', right: spacing.xl, bottom: spacing.md, flexDirection: 'row', gap: spacing.sm }}>{(['AUTOMOTIVE', 'AERONAUTICS', 'RAIL', 'INDUSTRIAL'] as const).map((k) => <MachineImage key={k} width={64} sector={k} />)}</View> : null}
      <View style={{ maxWidth: width >= 620 ? '66%' : '100%', gap: spacing.xs }}>
        <Text accessibilityRole="header" {...(web ? ({ 'aria-level': 1 } as object) : {})} style={{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: width < 620 ? typography.size.xxl : typography.size.display, lineHeight: width < 620 ? 34 : 44 }}>Nouvelle demande</Text>
        <Text style={{ fontSize: typography.size.lg }}>Indiquez les pièces nécessaires à votre réparation.</Text>
        <Text variant="caption" muted>Nous cherchons dans le catalogue les pièces compatibles avec votre machine et disponibles en exemplaire contrôlé. Rien n'est réservé tant que vous n'avez pas accepté une proposition.</Text>
      </View>
    </View>
  );
}
