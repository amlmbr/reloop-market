/** Route « /repairers » : annuaire des réparateurs partenaires (B2B) : secteurs, catégories traitées, disponibilité, charge, contact. Tenu par l'administration et le commercial (ADR-044). */
import React, { useState } from 'react';
import { ScrollView, View } from 'react-native';
import * as Crypto from 'expo-crypto';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import type { Repairer, RepairerInput } from '@reloop/shared-types';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, Text, TextField, useLang, t } from '@reloop/ui';
import { availabilityLabel, categoryLabel, colors, spacing } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed } from '../services/queries';
import { useReferentials } from '../services/referentials';

const AVAILABILITIES = ['AVAILABLE', 'LIMITED', 'UNAVAILABLE'] as const;
const CATEGORIES = ['PUMP', 'ELECTRONIC_BOARD', 'MOTOR', 'SENSOR', 'ACCESSORY'] as const;
type Form = { id: string; name: string; contact_name: string; email: string; phone: string; city: string; specialties: string; sectors: string[]; categories: string[]; availability: (typeof AVAILABILITIES)[number]; max_open_jobs: string; active: boolean };
const blank = (): Form => ({ id: Crypto.randomUUID(), name: '', contact_name: '', email: '', phone: '', city: '', specialties: '', sectors: [], categories: [], availability: 'AVAILABLE', max_open_jobs: '5', active: true });
const fromRepairer = (r: Repairer): Form => ({ id: r.id, name: r.name, contact_name: r.contact_name ?? '', email: r.email ?? '', phone: r.phone ?? '', city: r.city ?? '', specialties: r.specialties ?? '', sectors: [...r.sectors], categories: [...r.categories],
  availability: r.availability as Form['availability'], max_open_jobs: String(r.max_open_jobs ?? 5), active: r.active ?? true });
const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

function RepairerForm({ initial, onDone, onCancel }: { initial: Form; onDone: () => void; onCancel: () => void }) {
  const api = useApi();
  const refs = useReferentials();
  const [f, setF] = useState<Form>(initial);
  const [problem, setProblem] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => {
      const jobs = Number(f.max_open_jobs);
      const body: RepairerInput = { name: f.name.trim(), contact_name: f.contact_name.trim() || null, email: f.email.trim() || null, phone: f.phone.trim() || null, city: f.city.trim() || null, country: 'FR', specialties: f.specialties.trim() || null,
        sectors: f.sectors, categories: f.categories as never, availability: f.availability, max_open_jobs: jobs, active: f.active };
      return api.putRepairer(f.id, body);
    },
    onSuccess: onDone,
    onError: (e) => setProblem(describeError(e)),
  });
  const submit = () => {
    if (f.name.trim().length < 2) return setProblem('Indiquez le nom du réparateur (2 caractères au moins).');
    if (f.sectors.length === 0) return setProblem('Choisissez au moins un secteur : il sert à proposer le bon réparateur pour un dossier.');
    if (!/^\d{1,3}$/.test(f.max_open_jobs) || Number(f.max_open_jobs) < 1 || Number(f.max_open_jobs) > 100) return setProblem('La charge maximale est un nombre entre 1 et 100.');
    setProblem(null);
    save.mutate();
  };
  return (
    <Card testID="repairer-form" style={{ gap: spacing.md }}>
      <Text variant="heading">{initial.name ? `Modifier ${initial.name}` : 'Nouveau réparateur partenaire'}</Text>
      <TextField label="Nom de l'entreprise" value={f.name} onChangeText={(v) => setF({ ...f, name: v })} testID="rf-name" />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
        <TextField label="Contact" value={f.contact_name} onChangeText={(v) => setF({ ...f, contact_name: v })} testID="rf-contact" style={{ flexGrow: 1, flexBasis: 200 }} />
        <TextField label="E-mail" value={f.email} onChangeText={(v) => setF({ ...f, email: v })} testID="rf-email" autoCapitalize="none" keyboardType="email-address" style={{ flexGrow: 1, flexBasis: 200 }} />
        <TextField label="Téléphone" value={f.phone} onChangeText={(v) => setF({ ...f, phone: v })} testID="rf-phone" style={{ flexGrow: 1, flexBasis: 160 }} />
        <TextField label="Ville" value={f.city} onChangeText={(v) => setF({ ...f, city: v })} testID="rf-city" style={{ flexGrow: 1, flexBasis: 160 }} />
      </View>
      <TextField label="Spécialités (facultatif)" value={f.specialties} onChangeText={(v) => setF({ ...f, specialties: v })} testID="rf-specialties" />
      <Text variant="small" muted>Secteurs traités (au moins un)</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Secteurs traités')}>
        {refs.sectors.map((s) => <Button key={s.code} testID={`rf-sector-${s.code}`} label={s.label} selected={f.sectors.includes(s.code)} variant={f.sectors.includes(s.code) ? 'primary' : 'secondary'} onPress={() => setF({ ...f, sectors: toggle(f.sectors, s.code) })} />)}
      </View>
      <Text variant="small" muted>Catégories d'équipement traitées (aucune = toutes)</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Catégories traitées')}>
        {CATEGORIES.map((c) => <Button key={c} testID={`rf-category-${c}`} label={categoryLabel[c] ?? c} selected={f.categories.includes(c)} variant={f.categories.includes(c) ? 'primary' : 'secondary'} onPress={() => setF({ ...f, categories: toggle(f.categories, c) })} />)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, alignItems: 'center' }} accessibilityRole="toolbar" accessibilityLabel={t('Disponibilité')}>
        {AVAILABILITIES.map((a) => <Button key={a} testID={`rf-availability-${a}`} label={availabilityLabel[a].label} selected={f.availability === a} variant={f.availability === a ? 'primary' : 'secondary'} onPress={() => setF({ ...f, availability: a })} />)}
        <TextField label="Interventions simultanées au maximum" value={f.max_open_jobs} onChangeText={(v) => setF({ ...f, max_open_jobs: v })} testID="rf-max" keyboardType="number-pad" style={{ width: 200 }} />
        <Button testID="rf-active" label={f.active ? 'Fiche active' : 'Fiche désactivée'} selected={f.active} variant={f.active ? 'secondary' : 'ghost'} onPress={() => setF({ ...f, active: !f.active })} />
      </View>
      {problem ? <Notice tone="danger" testID="rf-problem">{problem}</Notice> : null}
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        <Button testID="repairer-save" label="Enregistrer" loading={save.isPending} onPress={submit} />
        <Button testID="repairer-cancel" label="Annuler" variant="ghost" onPress={onCancel} />
      </View>
    </Card>
  );
}

export default function RepairersPage() {
  useLang();
  const api = useApi();
  const qc = useQueryClient();
  const allowed = useAllowed('repairers.read');
  const canWrite = useAllowed('repairers.write');
  const refs = useReferentials(allowed);
  const [sector, setSector] = useState<string | undefined>();
  const [category, setCategory] = useState<string | undefined>();
  const [availability, setAvailability] = useState<string | undefined>();
  const [form, setForm] = useState<Form | null>(null);
  const q = useQuery({ queryKey: ['repairers', sector, category, availability], enabled: allowed, placeholderData: (p) => p, refetchInterval: 20_000,
    queryFn: () => api.repairers({ sector, category, availability, pageSize: 100 }) });
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['repairers'] }); };
  const setAvail = useMutation({ mutationFn: (v: { id: string; a: (typeof AVAILABILITIES)[number] }) => api.setRepairerAvailability(v.id, v.a), onSuccess: refresh });
  if (!allowed) return <View style={{ padding: spacing.lg }}><PageHeader title="Réparateurs" /><NoRight what="L'annuaire des réparateurs partenaires est réservé aux rôles administrateur, commercial, logistique et analyste." /></View>;
  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1200, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Réparateurs partenaires" subtitle="Entreprises partenaires qui réparent, par secteur et par catégorie d'équipement. Le personnel les contacte depuis un dossier de réparation et suit l'intervention jusqu'à la fin."
        right={canWrite ? <Button testID="repairer-new" label="Ajouter un réparateur" onPress={() => setForm(blank())} /> : undefined} />
      {form ? <RepairerForm key={form.id} initial={form} onDone={() => { setForm(null); refresh(); }} onCancel={() => setForm(null)} /> : null}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par secteur')}>
        <Button testID="rsector-all" label="Tous les secteurs" selected={!sector} variant={sector ? 'secondary' : 'primary'} onPress={() => setSector(undefined)} />
        {refs.sectors.map((s) => <Button key={s.code} testID={`rsector-${s.code}`} label={s.label} selected={sector === s.code} variant={sector === s.code ? 'primary' : 'secondary'} onPress={() => setSector(s.code)} />)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par catégorie et disponibilité')}>
        <Button testID="rcat-all" label="Toutes catégories" selected={!category} variant={category ? 'ghost' : 'primary'} onPress={() => setCategory(undefined)} />
        {CATEGORIES.map((c) => <Button key={c} testID={`rcat-${c}`} label={categoryLabel[c] ?? c} selected={category === c} variant={category === c ? 'primary' : 'ghost'} onPress={() => setCategory(c)} />)}
        <Button testID="ravail-all" label="Toute disponibilité" selected={!availability} variant={availability ? 'ghost' : 'primary'} onPress={() => setAvailability(undefined)} />
        {AVAILABILITIES.map((a) => <Button key={a} testID={`ravail-${a}`} label={availabilityLabel[a].label} selected={availability === a} variant={availability === a ? 'primary' : 'ghost'} onPress={() => setAvailability(a)} />)}
      </View>
      {setAvail.isError ? <Notice tone="danger" testID="repairers-action-error">{describeError(setAvail.error)}</Notice> : null}
      {q.isLoading ? <LoadingList testID="repairers-loading" /> : q.isError ? (
        <ErrorState testID="repairers-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
      ) : q.data?.items.length === 0 ? <EmptyState testID="repairers-empty" title="Aucun réparateur" hint="Aucun réparateur ne correspond à ces filtres." /> : (
        <View testID="repairers-list" style={{ gap: spacing.sm }}>
          <Text variant="small" muted testID="repairers-count">{q.data?.total} réparateur(s)</Text>
          {q.data?.items.map((r) => {
            const a = availabilityLabel[r.availability] ?? { label: r.availability, tone: 'neutral' as const };
            return (
              <Card key={r.id} testID={`repairer-row-${r.id}`} accessibilityLabel={t(`Réparateur ${r.name}`)} style={{ gap: spacing.xs }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                  <Text variant="heading" style={{ flexShrink: 1 }}>{r.name}</Text>
                  <View style={{ flexDirection: 'row', gap: spacing.sm }}>
                    {r.active === false ? <Badge label="Fiche désactivée" tone="neutral" /> : null}
                    {r.synthetic ? <Badge label="Démonstration" tone="neutral" /> : null}
                    <Badge testID={`repairer-availability-${r.id}`} label={a.label} tone={a.tone} />
                  </View>
                </View>
                <Text variant="small" muted>{[r.city, r.country].filter(Boolean).join(', ')} · {r.sectors.map((s) => refs.sectorName(s)).join(', ')}</Text>
                <Text variant="small">Catégories : {r.categories.length ? r.categories.map((c) => categoryLabel[c] ?? c).join(', ') : 'toutes'}{r.specialties ? ` · ${r.specialties}` : ''}</Text>
                <Text variant="small" muted>Contact : {[r.contact_name, r.email, r.phone].filter(Boolean).join(' · ') || 'non renseigné'}</Text>
                <Text variant="small" testID={`repairer-load-${r.id}`}>Interventions en cours : {r.open_jobs ?? 0} / {r.max_open_jobs ?? '—'}</Text>
                {canWrite ? (
                  <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', marginTop: spacing.xs }}>
                    {AVAILABILITIES.filter((x) => x !== r.availability).map((x) => <Button key={x} testID={`repairer-set-${x}-${r.id}`} label={`Passer en « ${availabilityLabel[x].label} »`} variant="ghost" loading={setAvail.isPending && setAvail.variables?.id === r.id && setAvail.variables?.a === x} onPress={() => setAvail.mutate({ id: r.id, a: x })} />)}
                    <Button testID={`repairer-edit-${r.id}`} label="Modifier" variant="secondary" onPress={() => setForm(fromRepairer(r))} />
                  </View>
                ) : null}
              </Card>
            );
          })}
        </View>
      )}
    </ScrollView>
  );
}
