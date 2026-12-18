/** Route « /repairs » : demandes de réparation, propositions expliquées, décision pour le compte du client, clôture (extension A1/A3). */
import React, { useEffect, useRef, useState } from 'react';
import { useLocalSearchParams } from 'expo-router';
import { ScrollView, View } from 'react-native';
import * as Crypto from 'expo-crypto';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import type { RepairAssignment } from '@reloop/shared-types';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, ProposalCard, RepairStatusBadge, Text, TextField, formatDateTime, formatMoney, useLang, t } from '@reloop/ui';
import { assignmentStatus, availabilityLabel, categoryLabel, colors, repairStatus, spacing } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed } from '../services/queries';
import { useReferentials } from '../services/referentials';

const who = (a: string) => (a.length > 14 ? `${a.slice(0, 8)}…` : a);
const STATUSES = ['SUBMITTED', 'MATCHED', 'NO_MATCH', 'ACCEPTED', 'COMPLETED', 'CANCELLED'];
const URGENCY_LABEL: Record<string, string> = { LOW: 'Basse', NORMAL: 'Normale', HIGH: 'Haute', CRITICAL: 'Critique' };
const URGENCY_TONE: Record<string, 'neutral' | 'info' | 'warning' | 'danger'> = { LOW: 'neutral', NORMAL: 'info', HIGH: 'warning', CRITICAL: 'danger' };
const STAGE_LABEL: Record<string, string> = { NONE: 'aucune pièce disponible', PROPOSED: 'proposée (rien de réservé)', RESERVED: 'réservée', INSTALLED: 'installée' };


const NEXT: Record<string, [string, string][]> = {
  CONTACTED: [['ACCEPTED', 'Le réparateur accepte'], ['DECLINED', 'Le réparateur refuse']],
  ACCEPTED: [['IN_PROGRESS', 'Intervention commencée']],
  IN_PROGRESS: [['COMPLETED', 'Intervention terminée']],
};

/** Réparateur partenaire du dossier (ADR-044) : suggestions classées par domaine et disponibilité, contact, puis suivi de l'intervention jusqu'à la fin. */
function RepairerPanel({ repairId, requestStatus, sector, assignment }: { repairId: string; requestStatus: string; sector?: string | null; assignment?: RepairAssignment | null }) {
  const api = useApi();
  const qc = useQueryClient();
  const canRead = useAllowed('repairers.read');
  const canWrite = useAllowed('repairers.write');
  const refs = useReferentials(canRead);
  const [note, setNote] = useState('');
  const active = !!assignment && ['CONTACTED', 'ACCEPTED', 'IN_PROGRESS'].includes(assignment.status);
  const closed = ['COMPLETED', 'CANCELLED'].includes(requestStatus);
  const sug = useQuery({ queryKey: ['repairer-suggestions', repairId], enabled: canRead && !active && !closed, queryFn: () => api.repairerSuggestions(repairId) });
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['repair', repairId] }); void qc.invalidateQueries({ queryKey: ['repairer-suggestions', repairId] }); void qc.invalidateQueries({ queryKey: ['repairers'] }); };
  const contact = useMutation({ mutationFn: (rid: string) => api.assignRepairer(repairId, rid, note.trim() || undefined), onSuccess: () => { setNote(''); refresh(); } });
  const move = useMutation({ mutationFn: (to: 'ACCEPTED' | 'DECLINED' | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED') => api.setAssignmentStatus(repairId, to, note.trim() || undefined), onSuccess: () => { setNote(''); refresh(); } });
  if (!canRead) return null;
  const err = [contact, move].find((m) => m.isError)?.error;
  const st = assignment ? assignmentStatus[assignment.status] : undefined;
  const rep = (assignment?.repairer ?? {}) as { name?: string; city?: string; contact_name?: string; email?: string; phone?: string };
  return (
    <View testID="repairer-panel" style={{ gap: spacing.sm, borderTopWidth: 1, borderTopColor: colors.border, paddingTop: spacing.md }}>
      <Text variant="heading">Réparateur partenaire</Text>
      <Text variant="small" muted>Secteur du dossier : {sector ? refs.sectorName(sector) : 'non précisé (tous les réparateurs de la catégorie sont proposés)'}</Text>
      {assignment ? (
        <View testID="assignment-card" style={{ gap: spacing.xs }}>
          <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
            <Text style={{ fontWeight: '700' }} testID="assignment-name">{rep.name}</Text>
            <Badge testID="assignment-status" label={st?.label ?? assignment.status} tone={st?.tone ?? 'neutral'} />
          </View>
          <Text variant="small" muted>{[rep.city, rep.contact_name, rep.email, rep.phone].filter(Boolean).join(' · ')}</Text>
          {assignment.note ? <Text variant="small" testID="assignment-note">Note : {assignment.note}</Text> : null}
          {assignment.status === 'CONTACTED' ? <Text variant="caption" muted testID="assignment-mail">{assignment.repairer_notified ? 'E-mail envoyé au réparateur (boîte de capture Mailpit).' : "E-mail non envoyé : contactez le réparateur par téléphone."}</Text> : null}
        </View>
      ) : null}
      {err ? <Notice tone="danger" testID="assignment-error">{describeError(err)}</Notice> : null}
      {active && canWrite ? (
        <View style={{ gap: spacing.sm }}>
          <TextField label="Note sur l'intervention (facultatif)" value={note} onChangeText={setNote} testID="assignment-note-input" />
          <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
            {(NEXT[assignment!.status] ?? []).map(([to, label]) => <Button key={to} testID={`assignment-${to}`} label={label} loading={move.isPending && move.variables === to} onPress={() => move.mutate(to as never)} />)}
            <Button testID="assignment-CANCELLED" label="Annuler l'intervention" variant="ghost" loading={move.isPending && move.variables === 'CANCELLED'} onPress={() => move.mutate('CANCELLED')} />
          </View>
        </View>
      ) : null}
      {!active && !closed ? (
        sug.isLoading ? <LoadingList rows={1} /> : sug.isError ? <Notice tone="warning" testID="suggestions-error">{describeError(sug.error)}</Notice> : (
          <View testID="repairer-suggestions" style={{ gap: spacing.sm }}>
            {assignment && ['DECLINED', 'CANCELLED'].includes(assignment.status) ? <Notice tone="info" testID="assignment-released">La dernière intervention ({rep.name}) est {assignment.status === 'DECLINED' ? 'refusée' : 'annulée'} : choisissez un autre réparateur.</Notice> : null}
            {(sug.data?.suggestions ?? []).length === 0 ? <Text variant="small" muted testID="suggestions-empty">Aucun réparateur disponible pour ce secteur et cette catégorie.</Text> : null}
            {canWrite && (sug.data?.suggestions ?? []).length > 0 ? <TextField label="Message pour le réparateur (facultatif)" value={note} onChangeText={setNote} testID="contact-note-input" /> : null}
            {(sug.data?.suggestions ?? []).map((x) => {
              const r = x.repairer as { id: string; name: string; city?: string; availability: string; open_jobs?: number; max_open_jobs?: number };
              const a = availabilityLabel[r.availability];
              return (
                <View key={r.id} testID={`suggestion-${r.id}`} style={{ gap: 2, borderWidth: 1, borderColor: colors.border, borderRadius: 12, padding: spacing.md }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
                    <Text style={{ fontWeight: '700' }}>{r.name}{r.city ? ` · ${r.city}` : ''}</Text>
                    <Badge label={a?.label ?? r.availability} tone={a?.tone ?? 'neutral'} />
                  </View>
                  <Text variant="caption" muted>{`Score ${x.score} : ${(x.reasons as string[]).join(' ; ')} · ${r.open_jobs ?? 0}/${r.max_open_jobs ?? '—'} interventions`}</Text>
                  {canWrite ? <Button testID={`contact-${r.id}`} label="Contacter ce réparateur" variant="secondary" loading={contact.isPending && contact.variables === r.id} onPress={() => contact.mutate(r.id)} /> : null}
                </View>
              );
            })}
            {(sug.data?.excluded ?? []).length > 0 ? <Text variant="caption" muted testID="suggestions-excluded">{`Écartés : ${(sug.data?.excluded ?? []).map((x) => `${(x.repairer as { name: string }).name} (${(x.excluded_because as string[]).join(', ')})`).join(' ; ')}`}</Text> : null}
          </View>
        )
      ) : null}
    </View>
  );
}

function Detail({ id, onClose }: { id: string; onClose: () => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const canDecide = useAllowed('repairs.decide');
  const canComplete = useAllowed('repairs.complete');
  const keys = useRef<Record<string, string>>({});
  const acceptLock = useRef(false);   // verrou local : un double clic n'envoie qu'UNE requête de réservation
  const [installedOn, setInstalledOn] = useState('');
  const q = useQuery({ queryKey: ['repair', id], refetchInterval: 10_000, queryFn: () => api.repair(id) });
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['repair', id] }); void qc.invalidateQueries({ queryKey: ['repairs'] }); void qc.invalidateQueries({ queryKey: ['units'] }); };
  const accept = useMutation({ mutationFn: (pid: string) => api.acceptProposal(id, pid, (keys.current[pid] ??= `admin-accept-${Crypto.randomUUID()}`)), onSuccess: refresh });
  const reject = useMutation({ mutationFn: (pid: string) => api.rejectProposal(id, pid), onSuccess: refresh });
  const rematch = useMutation({ mutationFn: () => api.rematchRepair(id), onSuccess: refresh });
  const cancel = useMutation({ mutationFn: () => api.cancelRepair(id, 'Annulée par le personnel'), onSuccess: refresh });
  const complete = useMutation({ mutationFn: () => api.completeRepair(id, installedOn.trim() || undefined), onSuccess: refresh });
  if (q.isLoading) return <LoadingList rows={1} />;
  if (q.isError) return <ErrorState testID="repair-detail-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  const r = q.data!;
  const err = [accept, reject, rematch, cancel, complete].find((m) => m.isError)?.error;
  return (
    <Card testID="repair-detail" style={{ gap: spacing.md, flexGrow: 1, flexBasis: 420, maxWidth: '100%' }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
        <Text variant="heading" testID="repair-detail-title">{r.equipment_model}</Text>
        <RepairStatusBadge status={r.status} />
      </View>
      <Text variant="small" muted>Demandeur : {who(r.requester ?? '')} · créée le {formatDateTime(r.created_at)}{r.budget_cents ? ` · budget ${formatMoney(r.budget_cents)}` : ''}{r.equipment_serial ? ` · machine n° ${r.equipment_serial}` : ''}</Text>
      <Text>{r.symptom}</Text>
      <View testID="detail-planning" style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
        <Badge label={`Urgence ${URGENCY_LABEL[r.urgency ?? 'NORMAL']}`} tone={URGENCY_TONE[r.urgency ?? 'NORMAL']} />
        <Badge label={`Quantité ${r.quantity ?? 1} par pièce`} tone="neutral" />
        {r.due_date ? <Badge testID="detail-due" label={`Échéance ${r.due_date}${r.overdue ? ' · dépassée' : ''}`} tone={r.overdue ? 'danger' : 'info'} /> : <Text variant="caption" muted>Sans échéance</Text>}
      </View>
      {r.documents?.length ? (
        <View testID="detail-documents" style={{ gap: 2 }}>
          <Text variant="small" muted>Documents joints (références, aucun fichier) :</Text>
          {r.documents.map((d, i) => <Text key={i} variant="caption">{`${d.kind ?? 'OTHER'} · ${d.name}${d.url ? ` · ${d.url}` : ''}`}</Text>)}
        </View>
      ) : null}
      {r.needs && r.needs.length > 1 ? (
        <View testID="detail-needs" style={{ gap: 2 }}>
          <Text variant="small" muted>Couverture par pièce : {r.coverage?.covered}/{r.coverage?.required}{r.coverage?.complete ? ' — entièrement couverte' : ''}</Text>
          {r.needs.map((n, i) => <Text key={i} variant="caption" testID={`need-${n.category}`}>{`${n.category ? categoryLabel[n.category] ?? n.category : 'Pièce'} : ${STAGE_LABEL[n.stage] ?? n.stage}`}</Text>)}
        </View>
      ) : null}
      {r.match_error ? <Notice tone="warning" testID="detail-match-error">{r.match_error}</Notice> : null}
      {err ? <Notice tone="danger" testID="detail-action-error">{describeError(err)}</Notice> : null}
      {!canDecide && !canComplete ? <Notice tone="info" testID="read-only-notice">Lecture seule : votre rôle ne permet pas de décider pour le client.</Notice> : null}

      {r.proposals?.map((p) => (
        <ProposalCard key={p.id} p={p as never} canDecide={canDecide && r.status === 'MATCHED'} busy={accept.isPending && accept.variables === p.id}
          onAccept={() => { if (acceptLock.current) return; acceptLock.current = true; accept.mutate(p.id, { onSettled: () => { acceptLock.current = false; } }); }} onReject={() => reject.mutate(p.id)} />
      ))}
      {r.proposals?.some((p) => p.unit_id) ? (
        <Text variant="caption" muted testID="staff-unit-info">{r.proposals.filter((p) => p.status === 'ACCEPTED').map((p) => `Exemplaire ${p.unit_serial} · identifiant ${p.unit_id} · entrepôt ${p.warehouse_id}`).join(' ; ') || 'Aucun exemplaire réservé.'}</Text>
      ) : null}
      {r.excluded?.length ? (
        <View style={{ gap: 2 }} testID="detail-excluded">
          <Text variant="small" muted>Écartées :</Text>
          {r.excluded.map((e) => <Text key={e.product_id} variant="caption" muted>{`${e.product_name} — ${(e.reasons ?? []).join(' ; ')}`}</Text>)}
        </View>
      ) : null}

      <RepairerPanel repairId={id} requestStatus={r.status} sector={r.sector} assignment={r.assignment as RepairAssignment | null | undefined} />

      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        {canDecide && ['SUBMITTED', 'MATCHED', 'NO_MATCH'].includes(r.status) ? <Button testID="detail-rematch" label="Relancer la recherche" variant="secondary" loading={rematch.isPending} onPress={() => rematch.mutate()} /> : null}
        {canDecide && ['SUBMITTED', 'MATCHED', 'NO_MATCH', 'ACCEPTED'].includes(r.status) ? <Button testID="detail-cancel" label="Annuler la demande" variant="ghost" loading={cancel.isPending} onPress={() => cancel.mutate()} /> : null}
      </View>
      {canComplete && r.status === 'ACCEPTED' ? (
        <View style={{ gap: spacing.sm }}>
          <TextField label="Équipement receveur (facultatif : modèle et numéro de série par défaut)" value={installedOn} onChangeText={setInstalledOn} testID="installed-on" />
          <Button testID="detail-complete" label="Clôturer : pièce installée" loading={complete.isPending} onPress={() => complete.mutate()} />
        </View>
      ) : null}
      <View testID="detail-history" style={{ gap: 2 }}>
        <Text variant="heading">Historique</Text>
        {r.history?.map((h, i) => <Text key={i} variant="small" muted>{`${h.occurred_at ? formatDateTime(h.occurred_at) : ''} · ${h.event_type} · ${h.from_status ?? '—'} → ${h.to_status} · ${who(h.actor ?? "")}`}</Text>)}
      </View>
      <Button testID="repair-detail-close" label="Fermer" variant="ghost" onPress={onClose} />
    </Card>
  );
}

export default function RepairsPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const api = useApi();
  const allowed = useAllowed('repairs.read');
  // Liens profonds (assistant) : ?status=NO_MATCH et ?open=<uuid> — revalidés, jamais appliqués tels quels.
  const params = useLocalSearchParams<{ status?: string; open?: string }>();
  const okStatus = (v?: string) => (v && STATUSES.includes(v as never) ? v : undefined);
  const okId = (v?: string) => (v && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v) ? v.toLowerCase() : null);
  const [status, setStatus] = useState<string | undefined>(okStatus(params.status));
  const [page, setPage] = useState(1);
  const [urgency, setUrgency] = useState<string | undefined>();
  const [overdue, setOverdue] = useState(false);
  const [byPriority, setByPriority] = useState(false);
  const [selected, setSelected] = useState<string | null>(okId(params.open));
  useEffect(() => { if (params.status !== undefined) { setStatus(okStatus(params.status)); setPage(1); } }, [params.status]);
  useEffect(() => { if (params.open !== undefined) setSelected(okId(params.open)); }, [params.open]);
  const q = useQuery({ queryKey: ['repairs', status, urgency, overdue, byPriority, page], enabled: allowed, placeholderData: (p) => p, refetchInterval: 15_000,
    queryFn: () => api.repairs({ status, page, pageSize: 10, urgency, overdue, sort: byPriority ? 'priority' : 'created' }) });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  if (!allowed) return <View style={{ padding: spacing.lg }}><PageHeader title="Réparations" /><NoRight what="Les demandes de réparation sont réservées aux rôles administrateur, commercial, logistique et analyste." /></View>;
  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1200, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Réparations" subtitle="Demandes des clients, propositions expliquées, réservation d'exemplaires et clôture." />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par statut')}>
        <Button testID="rstatus-all" label="Toutes" selected={!status} variant={status ? 'secondary' : 'primary'} onPress={() => { setStatus(undefined); setPage(1); }} />
        {STATUSES.map((s) => <Button key={s} testID={`rstatus-${s}`} label={repairStatus[s]?.label ?? s} selected={status === s} variant={status === s ? 'primary' : 'secondary'} onPress={() => { setStatus(s); setPage(1); }} />)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, alignItems: 'center' }} accessibilityRole="toolbar" accessibilityLabel={t("Priorité de l'atelier")}>
        <Button testID="rsort-priority" label="Par priorité" selected={byPriority} variant={byPriority ? 'primary' : 'secondary'} onPress={() => { setByPriority(true); setPage(1); }} />
        <Button testID="rsort-created" label="Plus récentes" selected={!byPriority} variant={!byPriority ? 'primary' : 'secondary'} onPress={() => { setByPriority(false); setPage(1); }} />
        <Button testID="rurgency-all" label="Toute urgence" selected={!urgency} variant={urgency ? 'ghost' : 'primary'} onPress={() => { setUrgency(undefined); setPage(1); }} />
        {Object.entries(URGENCY_LABEL).reverse().map(([k, l]) => <Button key={k} testID={`rurgency-${k}`} label={l} selected={urgency === k} variant={urgency === k ? 'primary' : 'ghost'} onPress={() => { setUrgency(k); setPage(1); }} />)}
        <Button testID="rfilter-overdue" label="Échéance dépassée" selected={overdue} variant={overdue ? 'primary' : 'ghost'} onPress={() => { setOverdue((o) => !o); setPage(1); }} />
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg, alignItems: 'flex-start' }}>
        <View style={{ flexGrow: 2, flexBasis: 380, maxWidth: '100%', gap: spacing.sm }}>
          {q.isLoading ? <LoadingList testID="repairs-loading" /> : q.isError ? <ErrorState testID="repairs-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
            : q.data?.items.length === 0 ? <EmptyState testID="repairs-empty" title="Aucune demande" hint="Aucune demande ne correspond au filtre." /> : (
            <>
              <Text variant="small" muted testID="repairs-count">{q.data?.total} demande(s) · page {page} sur {pages}</Text>
              {q.data?.items.map((r) => (
                <Card key={r.id} testID={`rrow-${r.id}`} accessibilityLabel={t(`Demande ${r.equipment_model}`)} onPress={() => setSelected(r.id)} style={{ gap: spacing.xs, borderColor: selected === r.id ? colors.accent : colors.border }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                    <Text variant="heading" style={{ flexShrink: 1 }}>{r.equipment_model}</Text><RepairStatusBadge status={r.status} />
                  </View>
                  <Text variant="small" muted numberOfLines={2}>{r.symptom}</Text>
                  <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}><Badge testID={`rurgency-badge-${r.id}`} label={URGENCY_LABEL[r.urgency ?? 'NORMAL']} tone={URGENCY_TONE[r.urgency ?? 'NORMAL']} />{r.overdue ? <Badge label="Échéance dépassée" tone="danger" /> : r.due_date ? <Badge label={`Pour le ${r.due_date}`} tone="info" /> : null}<Badge label={who(r.requester ?? '—')} tone="neutral" /><Text variant="caption" muted>{formatDateTime(r.created_at)}</Text></View>
                </Card>
              ))}
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                <Button testID="rpage-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((n) => n - 1)} />
                <Text variant="small" muted>Page {page} / {pages}</Text>
                <Button testID="rpage-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((n) => n + 1)} />
              </View>
            </>
          )}
        </View>
        {selected ? <Detail id={selected} onClose={() => setSelected(null)} /> : null}
      </View>
    </ScrollView>
  );
}
