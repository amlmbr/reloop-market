/**
 * Rapport HEBDOMADAIRE du chiffre d'affaires (ADR-035) : historique des révisions, consultation (chiffres, comparaison, jours, qualité, pilotage, conventions), téléchargement des
 * exports (PDF, XLSX, CSV) et relance d'une semaine terminée par l'administration. Les montants viennent du pipeline (Spark, Airflow) : l'écran ne calcule rien. Il dit toujours
 * que les paiements sont simulés ou en mode test, jamais un faux zéro pour une valeur inconnue. React Native pur : même code sur web, tablette et téléphone.
 */
import React, { useState } from 'react';
import { Platform, View } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, Text, formatDateTime, t } from '@reloop/ui';
import { colors, radii, spacing } from '@reloop/design-tokens';
import type { WeeklyRevenueReportDetail } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { useAllowed } from '../services/queries';
import { FORMAT_LABEL, NOTIFICATION_LABEL, OUTCOME_LABEL, REQUEST_STATUS_LABEL, REQUEST_STATUS_TONE, barHeights, euros, finishedWeeks, frDate, percent, reportFileName } from '../services/weeklyRevenue';

type Detail = WeeklyRevenueReportDetail & { detail: Record<string, any> };
const when = (v?: string | null) => (v ? formatDateTime(v) : 'inconnu');

function Figure({ id, label, value, hint }: { id: string; label: string; value: string; hint?: string }) {
  return (
    <View testID={`weekly-fig-${id}`} style={{ minWidth: 150, flexGrow: 1, flexBasis: 150, gap: 2, padding: spacing.sm, borderRadius: radii.md, backgroundColor: colors.surface }}>
      <Text variant="caption" muted>{label}</Text>
      <Text testID={`weekly-fig-${id}-value`} style={{ fontSize: 20, fontWeight: '700' }}>{value}</Text>
      {hint ? <Text variant="caption" muted>{hint}</Text> : null}
    </View>
  );
}

function download(api: ReturnType<typeof useApi>, r: Detail, format: 'pdf' | 'csv' | 'xlsx', onError: (m: string) => void) {
  if (Platform.OS !== 'web') { onError('Le téléchargement de fichiers est disponible sur la version web.'); return; }
  api.downloadWeeklyReport(r.id, format).then(({ blob }) => {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = reportFileName(r.week_label, r.revision, format); a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }).catch((e) => onError(describeError(e)));
}

function ReportView({ id, isAdmin }: { id: number; isAdmin: boolean }) {
  const api = useApi();
  const [err, setErr] = useState<string | null>(null);
  const q = useQuery({ queryKey: ['weekly-report', id], queryFn: () => api.weeklyReport(id) });
  if (q.isLoading) return <LoadingList rows={3} testID="weekly-detail-loading" />;
  if (q.isError) return <ErrorState testID="weekly-detail-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  const r = q.data as Detail;
  const d = r.detail;
  const daily = d.daily as { day: string; gross_cents: number; refund_cents: number; net_cash_cents: number; paid_orders: number }[];
  const heights = barHeights(daily.map((x) => x.net_cash_cents));
  const cmp = d.comparison;
  const anomalies = (d.quality.anomalies ?? []) as { code: string; message: string }[];
  return (
    <Card testID="weekly-detail" style={{ gap: spacing.md }}>
      <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
        <Text variant="heading" testID="weekly-title">Semaine {r.week_label}</Text>
        <Badge testID="weekly-revision" label={`Révision ${r.revision}`} tone={r.status === 'CURRENT' ? 'success' : 'neutral'} />
        <Badge testID="weekly-status" label={r.status === 'CURRENT' ? 'Courante' : 'Remplacée'} tone={r.status === 'CURRENT' ? 'success' : 'warning'} />
      </View>
      <Text variant="caption" muted testID="weekly-identity">
        Du {when(r.period_start)} inclus au {when(r.period_end)} exclu ({r.tz}) · calculé le {when(r.computed_at)} · dernière vérification {when(r.last_checked_at)} ·
        données ingérées jusqu'au {when(r.data_fresh_until)} · {r.calc_version} · curated v{r.curated_version} · exécution {r.run_id}
      </Text>
      <Notice tone="info" testID="weekly-test-money">Paiements simulés ou en mode test : ces montants ne correspondent à aucun encaissement réel.</Notice>
      {r.change_summary ? (
        <Notice tone="warning" testID="weekly-change">
          Cette révision remplace la révision {(r.change_summary as any).previous_revision} (correction tardive) : {Object.entries((r.change_summary as any).fields ?? {}).map(([k, c]: [string, any]) => `${k} ${c.before} → ${c.after}`).join(' ; ') || 'chiffres inchangés'}.
        </Notice>
      ) : null}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
        <Figure id="gross" label="CA payé brut" value={euros(r.gross_paid_cents)} />
        <Figure id="refunds" label="Remboursements" value={euros(r.refunds_cents)} />
        <Figure id="net" label="Encaissements nets" value={euros(r.net_cash_cents)} hint="brut moins remboursements" />
        <Figure id="sales" label="Ventes de la semaine" value={euros(r.sales_cents)} hint="commandes créées dans la semaine et payées" />
        <Figure id="paid" label="Commandes payées" value={String(r.paid_orders)} hint={`${r.created_orders} créées`} />
        <Figure id="basket" label="Panier moyen" value={euros(r.avg_basket_cents)} hint={r.avg_basket_cents == null ? 'aucune commande payée' : undefined} />
        <Figure id="declined" label="Tentatives refusées" value={String(r.declined_attempts)} hint="exclues du chiffre d'affaires" />
      </View>

      <Text variant="heading">Comparaison avec la semaine précédente</Text>
      {cmp.available ? (
        <View testID="weekly-comparison" style={{ gap: 2 }}>
          {([['gross_paid_cents', 'CA brut', true], ['refunds_cents', 'Remboursements', true], ['net_cash_cents', 'Encaissements nets', true], ['sales_cents', 'Ventes', true], ['paid_orders', 'Commandes payées', false]] as const).map(([k, label, money]) => (
            <Text key={k} variant="caption" testID={`weekly-cmp-${k}`}>{label} : {money ? euros(cmp[k].previous) : cmp[k].previous} avant, écart {money ? euros(cmp[k].delta) : cmp[k].delta} ({percent(cmp[k].percent)}){cmp[k].undefined_reason ? ` — ${cmp[k].undefined_reason}` : ''}</Text>
          ))}
        </View>
      ) : <Text variant="caption" muted testID="weekly-comparison-none">{cmp.reason}</Text>}

      <Text variant="heading">Encaissements nets par jour (heure de Paris)</Text>
      <View testID="weekly-days" accessibilityLabel={t('Encaissements nets par jour')} style={{ flexDirection: 'row', gap: spacing.xs, alignItems: 'flex-end', height: 96 }}>
        {daily.map((x, i) => (
          <View key={x.day} style={{ flex: 1, alignItems: 'center', gap: 2 }}>
            <View testID={`weekly-bar-${x.day}`} style={{ width: '100%', height: Math.max(2, Math.round(heights[i] * 70)), backgroundColor: x.net_cash_cents < 0 ? colors.emberStrong : colors.accent, borderRadius: 2 }} accessibilityLabel={t(`${frDate(x.day)} : ${euros(x.net_cash_cents)}`)} />
            <Text variant="caption" muted>{x.day.slice(8)}/{x.day.slice(5, 7)}</Text>
          </View>
        ))}
      </View>
      {(d.providers as any[]).map((p) => <Text key={p.provider} variant="caption" testID={`weekly-provider-${p.provider}`}>{p.provider} : {euros(p.gross_cents)} en {p.gross_count} paiement(s), {euros(p.refund_cents)} remboursé</Text>)}

      <Text variant="heading">Qualité des données</Text>
      <Text variant="caption" testID="weekly-quality">
        Doublons écartés : {d.quality.duplicates_removed.payments} paiement(s), {d.quality.duplicates_removed.refunds} remboursement(s) · événements tardifs : {d.quality.late_events} · en quarantaine (toutes catégories) : {d.quality.quarantined_events} · synthétiques exclus : {d.quality.synthetic_excluded}
      </Text>
      {anomalies.length === 0 ? <Text variant="caption" muted>Aucune anomalie de rapprochement détectée.</Text> : anomalies.map((a) => <Notice key={a.code} tone="warning" testID={`weekly-anomaly-${a.code}`}>{a.message}</Notice>)}

      <Text variant="heading">Pilotage</Text>
      <Text variant="caption" testID="weekly-pilotage">
        Réparations : {d.pilotage.repairs.requested ?? 0} demandée(s), {d.pilotage.repairs.completed ?? 0} terminée(s), {d.pilotage.repairs.cancelled ?? 0} annulée(s) · stock : {d.pilotage.low_stock_raised_in_week} référence(s) passée(s) sous le seuil cette semaine,
        {' '}{d.pilotage.snapshot.active_low_stock} alerte(s) active(s) au moment du calcul · livraisons : {d.pilotage.deliveries.reason}
      </Text>

      <Text variant="heading">Conventions et limites</Text>
      {Object.entries(d.conventions as Record<string, string>).map(([k, v]) => <Text key={k} variant="caption" muted>{k.replace(/_/g, ' ')} : {v}</Text>)}
      {(d.limits as string[]).map((l) => <Text key={l} variant="caption" muted>Limite : {l}</Text>)}

      {r.revisions.length > 1 ? (
        <View testID="weekly-revisions" style={{ gap: 2 }}>
          <Text variant="heading">Révisions de cette semaine</Text>
          {r.revisions.map((v) => <Text key={v.id} variant="caption">Révision {v.revision} · {v.status === 'CURRENT' ? 'courante' : 'remplacée'} · {v.computed_at ? formatDateTime(v.computed_at) : ''}</Text>)}
        </View>
      ) : null}

      {isAdmin && r.notifications ? (
        <View testID="weekly-notifications" style={{ gap: 2 }}>
          <Text variant="heading">Notifications par e-mail</Text>
          {(r.notifications as any[]).length === 0 ? <Text variant="caption" muted>Aucune notification enregistrée.</Text> : (r.notifications as any[]).map((n, i) => (
            <Text key={i} variant="caption" testID={`weekly-notif-${i}`}>{n.recipient} · {n.kind === 'REVISION' ? 'révision' : 'nouveau rapport'} · {NOTIFICATION_LABEL[n.status] ?? n.status}{n.detail ? ` (${n.detail})` : ''}</Text>
          ))}
        </View>
      ) : null}

      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        {r.formats.map((f) => <Button key={f} testID={`weekly-download-${f}`} variant="secondary" label={`${FORMAT_LABEL[f]} · empreinte vérifiable`} onPress={() => download(api, r, f as 'pdf' | 'csv' | 'xlsx', setErr)} />)}
      </View>
      {err ? <Notice tone="danger" testID="weekly-download-error">{err}</Notice> : null}
    </Card>
  );
}

export default function WeeklyRevenuePanel() {
  const api = useApi();
  const qc = useQueryClient();
  const canRun = useAllowed('revenue.run');
  const [openId, setOpenId] = useState<number | null>(null);
  const [week, setWeek] = useState<string>(() => finishedWeeks()[0].value);
  const [info, setInfo] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const list = useQuery({ queryKey: ['weekly-reports', all], queryFn: () => api.weeklyReports({ currentOnly: !all, pageSize: 50 }), refetchInterval: 15000 });
  const reqs = useQuery({ queryKey: ['weekly-requests'], queryFn: () => api.weeklyReportRequests(10), refetchInterval: (query) => ((query.state.data?.items ?? []).some((x) => x.status === 'PENDING' || x.status === 'RUNNING') ? 4000 : 30000) });
  const run = useMutation({
    mutationFn: () => api.requestWeeklyReport(week),
    onSuccess: (r) => { setInfo(r.already_in_flight ? 'Une demande est déjà en cours pour cette semaine : elle est suivie ci-dessous, aucune seconde demande n\'a été créée.' : 'Demande enregistrée : le pipeline la traite (environ 2 minutes).'); void qc.invalidateQueries({ queryKey: ['weekly-requests'] }); },
  });
  const weeks = finishedWeeks();
  return (
    <View testID="weekly-panel" style={{ gap: spacing.lg }}>
      <Notice tone="info">Rapport officiel calculé chaque lundi à 08:00 (heure de Paris) pour la semaine civile terminée, par un job Spark orchestré par Airflow. Montants en euros, paiements simulés ou en mode test.</Notice>

      {canRun ? (
        <Card testID="weekly-run" style={{ gap: spacing.sm }}>
          <Text variant="heading">Relancer une semaine</Text>
          <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }} accessibilityRole="radiogroup">
            {weeks.map((w) => <Button key={w.value} testID={`weekly-week-${w.value}`} label={w.label} variant={week === w.value ? 'primary' : 'secondary'} selected={week === w.value} onPress={() => setWeek(w.value)} />)}
          </View>
          <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center', flexWrap: 'wrap' }}>
            <Button testID="weekly-run-button" label="Relancer le rapport" loading={run.isPending} onPress={() => run.mutate()} />
            <Text variant="caption" muted>Mêmes chiffres : aucune nouvelle révision et aucun e-mail. Chiffres modifiés : révision numérotée et e-mail de correction.</Text>
          </View>
          {info ? <Notice tone="success" testID="weekly-run-info">{info}</Notice> : null}
          {run.isError ? <Notice tone="danger" testID="weekly-run-error">{describeError(run.error)}</Notice> : null}
        </Card>
      ) : null}

      <Card testID="weekly-requests" style={{ gap: spacing.xs }}>
        <Text variant="heading">Demandes récentes</Text>
        {reqs.isLoading ? <LoadingList rows={1} /> : reqs.isError ? <ErrorState message={describeError(reqs.error)} onRetry={() => void reqs.refetch()} />
          : (reqs.data?.items.length ?? 0) === 0 ? <Text variant="caption" muted>Aucune demande de relance.</Text>
          : reqs.data!.items.map((x) => (
            <View key={x.id} testID={`weekly-request-${x.id}`} style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
              <Badge label={REQUEST_STATUS_LABEL[x.status] ?? x.status} tone={REQUEST_STATUS_TONE[x.status] ?? 'neutral'} />
              <Text variant="caption">semaine du {frDate(x.week_start)} · {x.requested_by}</Text>
              {x.outcome ? <Text variant="caption" muted>{OUTCOME_LABEL[x.outcome] ?? x.outcome}</Text> : null}
            </View>
          ))}
      </Card>

      <Card testID="weekly-history" style={{ gap: spacing.sm }}>
        <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
          <Text variant="heading">Historique</Text>
          <Button testID="weekly-toggle-all" variant="secondary" label={all ? 'Révisions courantes seulement' : 'Afficher toutes les révisions'} onPress={() => setAll(!all)} />
        </View>
        {list.isLoading ? <LoadingList rows={3} /> : list.isError ? <ErrorState testID="weekly-list-error" message={describeError(list.error)} onRetry={() => void list.refetch()} />
          : (list.data?.items.length ?? 0) === 0 ? <EmptyState title="Aucun rapport hebdomadaire pour l'instant" hint={canRun ? 'Relancez une semaine terminée ci-dessus.' : 'Le prochain est calculé lundi à 08:00 (heure de Paris).'} />
          : list.data!.items.map((r) => (
            <View key={r.id} style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
              <Button testID={`weekly-row-${r.id}`} variant={openId === r.id ? 'primary' : 'secondary'} label={`${r.week_label} · révision ${r.revision}`} onPress={() => setOpenId(r.id)} />
              <Text variant="caption">brut {euros(r.gross_paid_cents)} · net {euros(r.net_cash_cents)} · {r.paid_orders} commande(s) payée(s)</Text>
              {r.status === 'SUPERSEDED' ? <Badge label="remplacée" tone="warning" /> : null}
              <Text variant="caption" muted>calculé le {formatDateTime(r.computed_at)} · {r.trigger === 'SCHEDULED' ? 'planifié' : 'relance'}</Text>
            </View>
          ))}
      </Card>

      {openId ? <ReportView id={openId} isAdmin={canRun} /> : null}
    </View>
  );
}
