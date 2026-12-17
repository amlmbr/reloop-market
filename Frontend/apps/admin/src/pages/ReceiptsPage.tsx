/**
 * Route « /receipts » : réceptions de stock en trois étapes visibles — extraction du document, validation (raison précise de chaque attente), exécution validée par une personne
 * (ou automatique SEULEMENT si un administrateur a configuré une politique). Les quantités affichées sont calculées par le serveur ; le contenu du document est affiché comme TEXTE.
 * L'écriture passe par le service Stock avec vos droits : un document rejoué ne double jamais un stock.
 */
import React, { useEffect, useState } from 'react';
import { Platform, ScrollView, View } from 'react-native';
import { useLocalSearchParams } from 'expo-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError, type Receipt, type ReceiptLine, type ReceiptPolicy } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, Text, TextField, formatDateTime, useLang, t } from '@reloop/ui';
import { colors, spacing } from '@reloop/design-tokens';
import { NoRight, PageHeader } from '../components/Shell';
import { useApi } from '../api/ApiProvider';
import { useAllowed } from '../services/queries';

type Fmt = 'json' | 'csv' | 'xlsx';
const LINE_LABEL: Record<string, string> = { extracted: 'extraite', valid: 'valide', pending: 'en attente', rejected: 'rejetée', duplicate: 'doublon', applying: 'en cours', applied: 'appliquée', failed: 'échec' };
const LINE_TONE = { extracted: 'neutral', valid: 'info', pending: 'warning', rejected: 'danger', duplicate: 'danger', applying: 'info', applied: 'success', failed: 'danger' } as const;
const STATE_LABEL: Record<string, string> = { extracted: 'Extrait, non validé', validated: 'Validation requise', applying: 'Exécution en cours', applied: 'Appliqué', partial: 'Appliqué en partie', rejected: 'Rejeté', cancelled: 'Annulé' };
const STATE_TONE = { extracted: 'neutral', validated: 'warning', applying: 'info', applied: 'success', partial: 'warning', rejected: 'danger', cancelled: 'neutral' } as const;

/** Sélection d'un fichier (web) : texte pour JSON et CSV, base64 pour XLSX. Le contenu n'est jamais interprété côté navigateur. */
function pickFile(): Promise<{ name: string; format: Fmt; content: string; encoding: 'text' | 'base64' } | null> {
  return new Promise((resolve) => {
    if (Platform.OS !== 'web') { resolve(null); return; }
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.json,.csv,.xlsx';
    input.onchange = () => {
      const f = input.files?.[0];
      if (!f) { resolve(null); return; }
      const ext = f.name.split('.').pop()?.toLowerCase();
      const format: Fmt = ext === 'xlsx' ? 'xlsx' : ext === 'json' ? 'json' : 'csv';
      const rd = new FileReader();
      rd.onerror = () => resolve(null);
      rd.onload = () => {
        const r = String(rd.result);
        resolve({ name: f.name, format, content: format === 'xlsx' ? r.slice(r.indexOf(',') + 1) : r, encoding: format === 'xlsx' ? 'base64' : 'text' });
      };
      if (format === 'xlsx') rd.readAsDataURL(f); else rd.readAsText(f);
    };
    input.click();
  });
}

function Balance({ r }: { r: Receipt }) {
  const b = r.balance, q = b.quantities;
  return (
    <View testID="receipt-balance" style={{ gap: spacing.xs }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg }}>
        {[['Lignes', b.lines], ['Acceptées', b.accepted], ['En attente', b.pending], ['Rejetées', b.rejected], ['Appliquées', b.applied], ['Échecs', b.failed]].map(([k, v]) => (
          <View key={String(k)} style={{ minWidth: 90 }}><Text variant="caption" muted>{k}</Text><Text variant="heading" testID={`balance-${String(k)}`}>{String(v)}</Text></View>
        ))}
      </View>
      <Text variant="caption" muted testID="balance-quantities">
        Quantités calculées par le serveur : {q.applied} appliquée(s) · {q.accepted_not_applied} à appliquer · {q.pending} en attente · {q.rejected} rejetée(s)
      </Text>
    </View>
  );
}

function LineRow({ l, canWrite, busy, onReject, onReplay }: { l: ReceiptLine; canWrite: boolean; busy: boolean; onReject: () => void; onReplay: () => void }) {
  return (
    <View testID={`line-${l.line_ref}`} style={{ gap: 2, paddingVertical: spacing.xs, borderTopWidth: 1, borderTopColor: colors.border }}>
      <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
        <Text style={{ fontWeight: '600' }}>{l.line_ref}</Text>
        <Badge testID={`line-status-${l.line_ref}`} label={LINE_LABEL[l.status] ?? l.status} tone={LINE_TONE[l.status] ?? 'neutral'} />
        {l.normalized ? <Text variant="caption">{l.normalized.sku} · {l.normalized.warehouse_code} · {l.normalized.quantity} · {l.normalized.kind === 'unit' ? `exemplaire ${l.normalized.serial_number} (en attente de contrôle)` : 'quantité contrôlée'}</Text> : null}
        {canWrite && ['pending', 'valid'].includes(l.status) ? <Button testID={`reject-${l.line_ref}`} variant="secondary" label="Rejeter" disabled={busy} onPress={onReject} /> : null}
        {canWrite && l.status === 'failed' ? <Button testID={`replay-${l.line_ref}`} variant="secondary" label="Rejouer" disabled={busy} onPress={onReplay} /> : null}
      </View>
      {l.reason ? <Text variant="caption" testID={`line-reason-${l.line_ref}`}>{l.reason}</Text> : null}
      <Text variant="caption" muted numberOfLines={2}>Document : {JSON.stringify(l.raw)}</Text>
      {l.applied_by ? <Text variant="caption" muted>Appliquée par {l.applied_by}{l.applied_at ? ` le ${formatDateTime(l.applied_at)}` : ''} · {l.attempts} tentative(s)</Text> : null}
    </View>
  );
}

function Detail({ id, canWrite }: { id: string; canWrite: boolean }) {
  const api = useApi();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['receipt', id], retry: false, queryFn: () => api.receipt(id) });
  const [confirm, setConfirm] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const push = (r: Receipt) => { qc.setQueryData(['receipt', id], r); void qc.invalidateQueries({ queryKey: ['receipts'] }); };
  const apply = useMutation({ mutationFn: (refs?: string[]) => api.applyReceipt(id, refs), onSuccess: (r) => { push(r); setConfirm(false); setNote(r.execution?.stopped ? `Arrêt : ${r.execution.stopped.reason}` : null); } });
  const reval = useMutation({ mutationFn: () => api.revalidateReceipt(id), onSuccess: push });
  const cancel = useMutation({ mutationFn: () => api.cancelReceipt(id), onSuccess: push });
  const reject = useMutation({ mutationFn: (ref: string) => api.rejectReceiptLine(id, ref, 'rejetée depuis l\'écran Réceptions'), onSuccess: push });
  useEffect(() => { setConfirm(false); setNote(null); }, [id]);
  if (q.isLoading) return <LoadingList rows={3} testID="receipt-loading" />;
  if (q.isError) return <ErrorState testID="receipt-error" message={describeError(q.error)} onRetry={() => void q.refetch()} />;
  const r = q.data!;
  const valid = r.lines.filter((l) => l.status === 'valid');
  const bulk = valid.filter((l) => l.normalized?.kind === 'bulk').reduce((n, l) => n + (l.normalized?.quantity ?? 0), 0);
  const units = valid.filter((l) => l.normalized?.kind === 'unit').length;
  const failed = r.lines.filter((l) => l.status === 'failed');
  const busy = apply.isPending || reval.isPending || cancel.isPending || reject.isPending;
  const err = [apply, reval, cancel, reject].find((m) => m.isError)?.error;
  return (
    <View testID="receipt-detail" style={{ gap: spacing.md }}>
      <Card style={{ gap: spacing.sm }}>
        <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
          <Text variant="heading" testID="receipt-title">Document {r.receipt_ref}</Text>
          <Badge testID="receipt-state" label={STATE_LABEL[r.state] ?? r.state} tone={STATE_TONE[r.state] ?? 'neutral'} />
          <Badge label={r.mode === 'auto' ? 'application automatique (politique)' : 'validation par une personne'} tone="neutral" />
        </View>
        <Text variant="caption" muted>Format {r.format} · déposé par {r.owner}{r.created_at ? ` le ${formatDateTime(r.created_at)}` : ''}</Text>
        <Balance r={r} />
        {r.replayed ? <Notice tone="info" testID="receipt-replayed">Ce document avait déjà été déposé : voici son état actuel, rien n'a été réécrit.</Notice> : null}
        {r.validation && r.validation.state !== 'done' ? <Notice tone="warning" testID="receipt-validation-unavailable">Validation impossible ({r.validation.reason}). Les lignes sont extraites mais ni validées ni rejetées.</Notice> : null}
        {r.auto && !r.auto.applied_automatically && r.auto.reasons?.length ? <Notice tone="info" testID="receipt-auto-reasons">Pas d'application automatique : {r.auto.reasons.join(' ; ')}</Notice> : null}
        {note ? <Notice tone="danger" testID="receipt-stopped">{note}</Notice> : null}
        {err ? <Notice tone="danger" testID="receipt-action-error">{describeError(err)}</Notice> : null}
        {canWrite ? (
          <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
            <Button testID="receipt-apply" label={`Appliquer les ${valid.length} ligne(s) valide(s)`} disabled={busy || valid.length === 0 || confirm} onPress={() => setConfirm(true)} />
            {failed.length ? <Button testID="receipt-replay-all" variant="secondary" label={`Rejouer les ${failed.length} échec(s)`} disabled={busy} onPress={() => apply.mutate(failed.map((l) => l.line_ref))} /> : null}
            <Button testID="receipt-revalidate" variant="secondary" label="Revalider les lignes en attente" disabled={busy || r.balance.pending + (r.balance.by_status.extracted ?? 0) === 0} onPress={() => reval.mutate()} />
            <Button testID="receipt-cancel" variant="secondary" label="Annuler le lot" disabled={busy || r.balance.applied > 0 || r.state === 'cancelled'} onPress={() => cancel.mutate()} />
          </View>
        ) : null}
        {confirm ? (
          <Notice tone="warning" testID="receipt-confirm">
            <Text style={{ fontWeight: '600' }}>Confirmer l'écriture dans le stock</Text>
            <Text>{bulk} unité(s) vendable(s) ajoutée(s) (quantité contrôlée) et {units} exemplaire(s) créé(s) en attente de contrôle (non vendables). Un rejeu de ce document ne doublera rien.</Text>
            <View style={{ flexDirection: 'row', gap: spacing.sm, marginTop: spacing.sm }}>
              <Button testID="receipt-confirm-yes" label={apply.isPending ? 'Exécution en cours…' : 'Confirmer l\'application'} loading={apply.isPending} onPress={() => apply.mutate(undefined)} />
              <Button testID="receipt-confirm-no" variant="secondary" label="Annuler" disabled={apply.isPending} onPress={() => setConfirm(false)} />
            </View>
          </Notice>
        ) : null}
      </Card>
      <Card style={{ gap: spacing.xs }}>
        <Text variant="heading">Lignes</Text>
        {r.lines.map((l) => <LineRow key={l.id} l={l} canWrite={canWrite} busy={busy} onReject={() => reject.mutate(l.line_ref)} onReplay={() => apply.mutate([l.line_ref])} />)}
      </Card>
    </View>
  );
}

function Policy({ canEdit }: { canEdit: boolean }) {
  const api = useApi();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['receipt-policy'], retry: false, queryFn: () => api.receiptPolicy() });
  const [draft, setDraft] = useState<ReceiptPolicy | null>(null);
  const [wh, setWh] = useState('');
  useEffect(() => { if (q.data) { setDraft(q.data); setWh(q.data.allowed_warehouses.join(', ')); } }, [q.data]);
  const save = useMutation({ mutationFn: (p: ReceiptPolicy) => api.setReceiptPolicy(p), onSuccess: (p) => { qc.setQueryData(['receipt-policy'], p); } });
  if (q.isLoading) return <LoadingList rows={1} />;
  if (q.isError || !draft) return <ErrorState message={q.error ? describeError(q.error) : 'Politique indisponible'} onRetry={() => void q.refetch()} />;
  const num = (v: string, d: number) => { const n = Number(v); return Number.isFinite(n) && n > 0 ? Math.floor(n) : d; };
  const warehouses = wh.split(',').map((x) => Number(x.trim())).filter((n) => Number.isInteger(n) && n > 0);
  return (
    <Card testID="receipt-policy" style={{ gap: spacing.sm }}>
      <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
        <Text variant="heading">Application automatique</Text>
        <Badge testID="policy-state" label={q.data!.auto_apply_enabled ? 'Activée' : 'Désactivée'} tone={q.data!.auto_apply_enabled ? 'warning' : 'neutral'} />
      </View>
      <Text variant="caption" muted>Par défaut, rien n'est appliqué sans validation. Une politique d'administrateur peut autoriser l'application sans validation ligne par ligne, dans des limites explicites (rôles, entrepôts, formats, quantités). Une ligne sans numéro de série n'est valide que si le document déclare le contrôle réussi.</Text>
      <Text variant="caption">Entrepôts autorisés : {q.data!.allowed_warehouses.length ? q.data!.allowed_warehouses.join(', ') : t('aucun')} · formats : {q.data!.allowed_formats.join(', ')} · rôles : {q.data!.allowed_roles.join(', ')} · {q.data!.max_lines} lignes max · {q.data!.max_quantity_per_line} par ligne · {q.data!.max_total_quantity} au total</Text>
      {canEdit ? (
        <View style={{ gap: spacing.sm }}>
          <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
            <Button testID="policy-toggle" variant={draft.auto_apply_enabled ? 'primary' : 'secondary'} label={draft.auto_apply_enabled ? 'Application automatique : activée' : 'Application automatique : désactivée'} selected={draft.auto_apply_enabled}
              onPress={() => setDraft({ ...draft, auto_apply_enabled: !draft.auto_apply_enabled })} />
            {(['csv', 'json', 'xlsx'] as const).map((f) => (
              <Button key={f} testID={`policy-format-${f}`} variant={draft.allowed_formats.includes(f) ? 'primary' : 'secondary'} label={f.toUpperCase()} selected={draft.allowed_formats.includes(f)}
                onPress={() => setDraft({ ...draft, allowed_formats: draft.allowed_formats.includes(f) ? draft.allowed_formats.filter((x) => x !== f) : [...draft.allowed_formats, f] })} />
            ))}
          </View>
          <TextField testID="policy-warehouses" label="Entrepôts autorisés (identifiants séparés par des virgules ; vide = aucun)" value={wh} onChangeText={setWh} />
          <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
            <TextField testID="policy-max-lines" label="Lignes max" keyboardType="numeric" value={String(draft.max_lines)} onChangeText={(v) => setDraft({ ...draft, max_lines: num(v, draft.max_lines) })} style={{ minWidth: 120 }} />
            <TextField testID="policy-max-line" label="Quantité max par ligne" keyboardType="numeric" value={String(draft.max_quantity_per_line)} onChangeText={(v) => setDraft({ ...draft, max_quantity_per_line: num(v, draft.max_quantity_per_line) })} style={{ minWidth: 160 }} />
            <TextField testID="policy-max-total" label="Quantité totale max" keyboardType="numeric" value={String(draft.max_total_quantity)} onChangeText={(v) => setDraft({ ...draft, max_total_quantity: num(v, draft.max_total_quantity) })} style={{ minWidth: 160 }} />
          </View>
          <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center' }}>
            <Button testID="policy-save" label="Enregistrer la politique" loading={save.isPending} onPress={() => save.mutate({ ...draft, allowed_warehouses: warehouses })} />
            {save.isSuccess ? <Badge testID="policy-saved" label="Enregistrée" tone="success" /> : null}
          </View>
          {save.isError ? <Notice tone="danger" testID="policy-error">{describeError(save.error)}</Notice> : null}
        </View>
      ) : <Text variant="caption" muted>Seul un administrateur modifie cette politique.</Text>}
    </Card>
  );
}

export default function ReceiptsPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const canRead = useAllowed('receipts.read');
  const canWrite = useAllowed('receipts.write');
  const canPolicy = useAllowed('receipts.policy');
  const api = useApi();
  const qc = useQueryClient();
  const params = useLocalSearchParams<{ batch?: string }>();
  const [openId, setOpenId] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [format, setFormat] = useState<Fmt>('csv');
  const [ref, setRef] = useState('');
  const [useAuto, setUseAuto] = useState(false);
  const [file, setFile] = useState<{ name: string; format: Fmt; content: string; encoding: 'text' | 'base64' } | null>(null);
  useEffect(() => { if (params.batch && /^[0-9a-f-]{36}$/i.test(params.batch)) setOpenId(params.batch.toLowerCase()); }, [params.batch]);
  const list = useQuery({ queryKey: ['receipts'], enabled: canRead, retry: false, queryFn: () => api.receipts() });
  const upload = useMutation({
    mutationFn: () => api.uploadReceipt(file ? { format: file.format, content: file.content, encoding: file.encoding, name: file.name, receipt_ref: ref.trim() || undefined, review_only: !useAuto }
      : { format, content: text, encoding: 'text', receipt_ref: ref.trim() || undefined, review_only: !useAuto }),
    onSuccess: (r) => { qc.setQueryData(['receipt', r.id], r); setOpenId(r.id); void qc.invalidateQueries({ queryKey: ['receipts'] }); },
  });

  if (!canRead) return <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg }}><PageHeader title="Réceptions" /><NoRight what="Réservé à l'administration, à la logistique et à l'analyse." /></ScrollView>;
  const phase = upload.isPending ? 'Analyse du document en cours…' : upload.isError ? 'Échec du dépôt' : upload.isSuccess ? 'Document analysé' : 'Prêt';
  const hasInput = file !== null || text.trim().length > 0;

  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1100, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Réceptions" subtitle="Extraction, validation puis application d'un document de réception. Un rapport ou une alerte de stock bas ne crée jamais de quantité : seule une réception documentée le fait." />

      {canWrite ? (
        <Card testID="receipt-form" style={{ gap: spacing.md }}>
          <Text variant="heading">Déposer un document</Text>
          <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
            {Platform.OS === 'web' ? <Button testID="receipt-pick" variant="secondary" label={file ? `Fichier : ${file.name}` : 'Choisir un fichier (CSV, JSON, XLSX)'} onPress={() => void pickFile().then((f) => { if (f) { setFile(f); setText(''); } })} /> : null}
            {file ? <Button testID="receipt-clear-file" variant="secondary" label="Retirer le fichier" onPress={() => setFile(null)} /> : null}
          </View>
          {!file ? (
            <>
              <View style={{ flexDirection: 'row', gap: spacing.sm }}>
                {(['csv', 'json'] as const).map((f) => <Button key={f} testID={`receipt-format-${f}`} label={f.toUpperCase()} variant={format === f ? 'primary' : 'secondary'} selected={format === f} onPress={() => setFormat(f)} />)}
              </View>
              <TextField testID="receipt-text" label="…ou coller le contenu (colonnes : receipt_ref, line_ref, sku, warehouse, quantity, unit, serial_number, qc_state, origin)" multiline numberOfLines={6} value={text} onChangeText={setText} />
            </>
          ) : null}
          <TextField testID="receipt-ref" label="Référence du document de réception (si absente du document)" value={ref} onChangeText={setRef} />
          <Button testID="receipt-auto" variant={useAuto ? 'primary' : 'secondary'} selected={useAuto} label={useAuto ? 'Application selon la politique : oui' : 'Validation par une personne (recommandé)'} onPress={() => setUseAuto(!useAuto)} />
          <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center', flexWrap: 'wrap' }}>
            <Button testID="receipt-submit" label="Analyser le document" loading={upload.isPending} disabled={!hasInput} onPress={() => upload.mutate()} />
            <Badge testID="receipt-phase" label={phase} tone={upload.isError ? 'danger' : upload.isSuccess ? 'success' : upload.isPending ? 'info' : 'neutral'} />
          </View>
          {upload.isError ? <ErrorState testID="receipt-upload-error" message={describeError(upload.error)} correlationId={upload.error instanceof ApiError ? upload.error.correlationId : undefined} /> : null}
        </Card>
      ) : <Notice tone="info">Vous pouvez consulter les réceptions ; le dépôt et l'application sont réservés à l'administration et à la logistique.</Notice>}

      {openId ? <Detail id={openId} canWrite={canWrite} /> : null}

      <Policy canEdit={canPolicy} />

      <Card testID="receipt-history" style={{ gap: spacing.sm }}>
        <Text variant="heading">Derniers documents</Text>
        {list.isLoading ? <LoadingList rows={2} /> : list.isError ? <ErrorState message={describeError(list.error)} onRetry={() => void list.refetch()} />
          : list.data && list.data.items.length === 0 ? <EmptyState title="Aucun document de réception" hint="Déposez un fichier ci-dessus." />
          : list.data?.items.map((b) => (
            <View key={b.id} style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
              <Button testID={`open-receipt-${b.receipt_ref}`} variant="secondary" label={b.receipt_ref} onPress={() => setOpenId(b.id)} />
              <Badge label={STATE_LABEL[b.state] ?? b.state} tone={STATE_TONE[b.state as keyof typeof STATE_TONE] ?? 'neutral'} />
              <Text variant="caption" muted>{b.lines} ligne(s) · {b.applied} appliquée(s) · {b.pending} en attente · {b.rejected} rejetée(s) · {formatDateTime(b.created_at)}</Text>
            </View>
          ))}
      </Card>
    </ScrollView>
  );
}
