/**
 * Route « /reports » : rapports de l'assistant interne (journalier, hebdomadaire, à la demande).
 * Les chiffres sont CALCULÉS par le serveur à partir des API métier avec les droits de l'utilisateur ; l'écran affiche la période (et son fuseau), les filtres, les sources lues, la date de génération
 * et, surtout, les sections INDISPONIBLES avec leur cause : une source en erreur n'est jamais présentée comme « 0 ». Seuls les fichiers relus après génération sont téléchargeables.
 */
import React, { useState } from 'react';
import { Platform, ScrollView, View } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError, type AutomationResult, type Report, type ReportFile, type ReportRequest } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, Text, formatDateTime, useLang, t } from '@reloop/ui';
import { colors, spacing, displayLocale } from '@reloop/design-tokens';
import { NoRight, PageHeader } from '../components/Shell';
import { useApi } from '../api/ApiProvider';
import { useAllowed } from '../services/queries';
import WeeklyRevenuePanel from '../components/WeeklyRevenuePanel';
import MonthlyRevenuePanel from '../components/MonthlyRevenuePanel';

const KINDS: { id: ReportRequest['kind']; label: string; hint: string }[] = [
  { id: 'daily', label: 'Journalier', hint: 'La veille, jour civil complet (Europe/Paris)' },
  { id: 'weekly', label: 'Hebdomadaire', hint: 'Les 7 jours civils précédents' },
  { id: 'on_demand', label: 'À la demande', hint: 'Période au choix' },
];
const PERIODS: { id: NonNullable<ReportRequest['period']>; label: string }[] = [
  { id: 'today', label: "Aujourd'hui" }, { id: 'yesterday', label: 'Hier' }, { id: '7d', label: '7 jours' }, { id: '30d', label: '30 jours' },
];
const SECTION_LABEL: Record<string, string> = { orders: 'Commandes et paiements', repairs: 'Réparations', low_stock: 'Stock sous seuil' };
const FIELD_LABEL: Record<string, string> = {
  orders_total: 'Commandes', paid_orders: 'Commandes payées', revenue_eur: "Chiffre d'affaires (€)", average_basket_eur: 'Panier moyen (€)', payments_declined: 'Paiements refusés',
  repairs_total: 'Dossiers', blocked_count: 'Dossiers bloqués', lines_below_threshold: 'Lignes sous le seuil',
};
const FILE_LABEL: Record<ReportFile['format'], string> = { json: 'JSON', csv: 'CSV', md: 'Markdown', xlsx: 'Excel (XLSX)' };

function figure(v: unknown): string {
  if (v === null || v === undefined) return 'non applicable';
  if (typeof v === 'number') return v.toLocaleString(displayLocale());
  return String(v);
}

function Section({ name, data }: { name: string; data: Record<string, unknown> }) {
  const keys = Object.keys(FIELD_LABEL).filter((k) => k in data);
  const byStatus = data.by_status as Record<string, number> | undefined;
  const items = (data.items ?? data.blocked) as { product_id?: number; ref?: string; severity?: string; available?: number; threshold?: number; suggested_reorder_quantity?: number; status?: string; equipment_model?: string; age_days?: number }[] | undefined;
  return (
    <Card testID={`report-section-${name}`} style={{ gap: spacing.sm }}>
      <Text variant="heading">{SECTION_LABEL[name] ?? name}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg }}>
        {keys.map((k) => (
          <View key={k} style={{ minWidth: 130 }}>
            <Text variant="caption" muted>{FIELD_LABEL[k]}</Text>
            <Text variant="heading" testID={`figure-${name}-${k}`}>{figure(data[k])}</Text>
          </View>
        ))}
      </View>
      {byStatus ? <Text variant="caption" muted>{Object.entries(byStatus).map(([s, n]) => `${s} : ${n}`).join(' · ') || 'aucun statut'}</Text> : null}
      {items && items.length ? (
        <View style={{ gap: 2 }}>
          {items.slice(0, 8).map((i, n) => (
            <Text key={n} variant="caption">
              {i.product_id !== undefined ? `Produit ${i.product_id} · ${i.severity === 'RUPTURE' ? 'rupture' : 'sous seuil'} · disponible ${i.available} / seuil ${i.threshold} · réappro. suggéré : ${i.suggested_reorder_quantity}`
                : `Dossier ${i.ref} · ${i.status} · ${i.equipment_model} · ${i.age_days} j`}
            </Text>
          ))}
        </View>
      ) : null}
      {data.revenue_definition ? <Text variant="caption" muted>{String(data.revenue_definition)}</Text> : null}
      {data.blocked_definition ? <Text variant="caption" muted>Dossier bloqué : {String(data.blocked_definition)}</Text> : null}
      {data.scope_note ? <Text variant="caption" muted>{String(data.scope_note)}</Text> : null}
      {data.note ? <Text variant="caption" muted>{String(data.note)}</Text> : null}
      {data.truncated ? <Notice tone="warning">Lecture limitée : cette section est PARTIELLE (plafond de pages atteint).</Notice> : null}
    </Card>
  );
}

function download(api: ReturnType<typeof useApi>, report: Report, f: ReportFile, onError: (m: string) => void) {
  if (Platform.OS !== 'web') { onError('Le téléchargement de fichiers est disponible sur la version web.'); return; }
  api.downloadReport(report.id, f.format).then(({ blob }) => {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = `rapport-${report.id.slice(0, 8)}.${f.format}`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }).catch((e) => onError(describeError(e)));
}

function ReportView({ report }: { report: Report }) {
  const api = useApi();
  const [err, setErr] = useState<string | null>(null);
  return (
    <View testID="report-view" style={{ gap: spacing.md }}>
      <Card style={{ gap: spacing.xs }}>
        <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
          <Text variant="heading" testID="report-title">{report.title}</Text>
          <Badge testID="report-completeness" label={report.complete ? 'Complet' : 'Incomplet'} tone={report.complete ? 'success' : 'warning'} />
        </View>
        <Text testID="report-period">Période : {report.period.label}</Text>
        <Text variant="caption" muted testID="report-bounds">
          Du {formatDateTime(report.period.start)} (inclus) au {formatDateTime(report.period.end)} (exclu) · fuseau {report.period.timezone} · généré le {formatDateTime(report.generated_at)}
        </Text>
        <Text variant="caption" muted>Filtres : {Object.keys(report.filters).length ? JSON.stringify(report.filters) : t('aucun')}</Text>
      </Card>

      {report.unavailable.length > 0 ? (
        <Notice tone="warning" testID="report-unavailable">
          <Text style={{ fontWeight: '600' }}>Données indisponibles — ces sections ne sont PAS comptées à zéro :</Text>
          {report.unavailable.map((u) => <Text key={u.section}>• {SECTION_LABEL[u.section] ?? u.section} : {u.reason}</Text>)}
        </Notice>
      ) : null}

      {Object.entries(report.sections).map(([name, data]) => <Section key={name} name={name} data={data} />)}

      {report.suggested_actions?.length ? (
        <Card testID="report-drafts" style={{ gap: spacing.sm }}>
          <Text variant="heading">Brouillons d'actions</Text>
          <Text variant="caption" muted>Propositions déduites des chiffres ci-dessus. Rien n'est exécuté ni envoyé.</Text>
          {report.suggested_actions.map((a) => (
            <View key={a.type} style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'flex-start' }}>
              <Badge label="brouillon" tone="neutral" />
              <Text style={{ flex: 1 }}>{a.text}</Text>
            </View>
          ))}
        </Card>
      ) : null}

      <Card style={{ gap: spacing.sm }}>
        <Text variant="heading">Sources lues</Text>
        {report.sources.map((s, i) => (
          <Text key={i} variant="caption" testID="report-source">{s.api} · lu le {formatDateTime(s.fetched_at)} · {s.rows_read ?? '?'} ligne(s){s.truncated ? ' · TRONQUÉ' : ''}</Text>
        ))}
        {report.sources.length === 0 ? <Text variant="caption" muted>Aucune source n'a pu être lue.</Text> : null}
      </Card>

      <Card style={{ gap: spacing.sm }}>
        <Text variant="heading">Fichiers</Text>
        <Text variant="caption" muted>Chaque fichier est généré puis relu et comparé au rapport ; un fichier non vérifié n'est pas proposé.</Text>
        <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
          {report.files.filter((f) => f.verified).map((f) => (
            <Button key={f.format} testID={`download-${f.format}`} variant="secondary" label={`${FILE_LABEL[f.format]} · vérifié`} onPress={() => download(api, report, f, setErr)} />
          ))}
        </View>
        {report.files.some((f) => !f.verified) ? <Notice tone="danger">Fichier(s) non vérifié(s), non proposés : {report.files.filter((f) => !f.verified).map((f) => f.format).join(', ')}.</Notice> : null}
        {err ? <Notice tone="danger" testID="download-error">{err}</Notice> : null}
        <Text variant="caption" muted>PDF : non fourni dans cette version.</Text>
      </Card>
    </View>
  );
}

const IDENT_LABEL: Record<string, string> = { NOT_CONFIGURED: 'Identité de service non configurée', CONFIGURED_UNTESTED: 'Identité configurée, non testée', READY: 'Identité de service prête', UNAVAILABLE: 'Identité de service indisponible' };
const RUN_TONE = { done: 'success', partial: 'warning', failed: 'danger', skipped: 'neutral', running: 'info' } as const;
const AUTO_LABEL: Record<string, string> = { daily_report: 'Rapport journalier', weekly_report: 'Rapport hebdomadaire', low_stock_replenishment: 'Plan de réapprovisionnement (stock sous seuil)' };

/** Automatisations : état réel de l'identité de service et des exécutions ; le déclenchement manuel (administrateur) agit avec ses propres droits et reste idempotent par fenêtre. */
function Automations({ canRun, onDone }: { canRun: boolean; onDone: () => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['automations'], retry: false, queryFn: () => api.automations() });
  const [res, setRes] = useState<AutomationResult[] | null>(null);
  const run = useMutation({ mutationFn: () => api.runAutomations(), onSuccess: (r) => { setRes(r.results); void qc.invalidateQueries({ queryKey: ['automations'] }); onDone(); } });
  if (q.isLoading) return <LoadingList rows={1} testID="automations-loading" />;
  if (q.isError) return <ErrorState testID="automations-error" message={describeError(q.error)} onRetry={() => void q.refetch()} />;
  const d = q.data!;
  return (
    <Card testID="automations" style={{ gap: spacing.sm }}>
      <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
        <Text variant="heading">Automatisations</Text>
        <Badge testID="automation-identity" label={IDENT_LABEL[d.identity.state] ?? d.identity.state} tone={d.identity.state === 'READY' ? 'success' : d.identity.state === 'NOT_CONFIGURED' ? 'neutral' : 'warning'} />
        <Badge testID="automation-scheduler" label={d.scheduler.running ? 'Planification active' : 'Planification arrêtée'} tone={d.scheduler.running ? 'success' : 'neutral'} />
      </View>
      {d.identity.detail ? <Text variant="caption" muted testID="automation-identity-detail">{d.identity.detail}</Text> : null}
      <Text variant="caption" muted>{d.sending}. Fenêtres : jours civils Europe/Paris, une exécution par fenêtre.</Text>
      {d.automations.map((a) => (
        <View key={a.name} testID={`automation-${a.name}`} style={{ gap: 2 }}>
          <Text style={{ fontWeight: '600' }}>{AUTO_LABEL[a.name] ?? a.name}</Text>
          <Text variant="caption" muted>{a.description}</Text>
          <Text variant="caption">{a.last_run ? `Dernière exécution : fenêtre ${a.last_run.window_key} · ${a.last_run.state}${a.last_run.detail?.attempts ? ` · ${a.last_run.detail.attempts} essai(s)` : ''}` : 'Aucune exécution enregistrée'}</Text>
        </View>
      ))}
      {canRun ? (
        <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center', flexWrap: 'wrap' }}>
          <Button testID="automation-run" variant="secondary" label="Exécuter maintenant (mes droits)" loading={run.isPending} onPress={() => run.mutate()} />
          <Text variant="caption" muted>Rejouable : une fenêtre déjà traitée est ignorée.</Text>
        </View>
      ) : null}
      {run.isError ? <Notice tone="danger" testID="automation-run-error">{describeError(run.error)}</Notice> : null}
      {res ? <View testID="automation-results" style={{ gap: 2 }}>{res.map((r, i) => <Text key={i} variant="caption">{AUTO_LABEL[r.automation] ?? r.automation}{r.window ? ` · ${r.window}` : ''} → {r.state === 'skipped' ? 'ignorée (déjà traitée)' : r.state}{r.message ? ` (${r.message})` : ''}</Text>)}</View> : null}
    </Card>
  );
}

function AssistantReports({ tabs }: { tabs?: React.ReactNode }) {
  const allowed = useAllowed('reports.use');
  const canSeeAuto = useAllowed('automations.read');
  const canRunAuto = useAllowed('automations.run');
  const api = useApi();
  const qc = useQueryClient();
  const [kind, setKind] = useState<ReportRequest['kind']>('daily');
  const [period, setPeriod] = useState<NonNullable<ReportRequest['period']>>('7d');
  const [openId, setOpenId] = useState<string | null>(null);
  const list = useQuery({ queryKey: ['reports'], enabled: allowed, retry: false, queryFn: () => api.reports(10) });
  const detail = useQuery({ queryKey: ['report', openId], enabled: allowed && !!openId, retry: false, queryFn: () => api.report(openId!) });
  const gen = useMutation({
    mutationFn: () => api.createReport(kind === 'on_demand' ? { kind, period } : { kind }),
    onSuccess: (r) => { setOpenId(r.id); qc.setQueryData(['report', r.id], r); void qc.invalidateQueries({ queryKey: ['reports'] }); },
  });

  if (!allowed) return <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg }}><PageHeader title="Rapports" /><NoRight what="Réservé au personnel de l'atelier." /></ScrollView>;
  const phase = gen.isPending ? 'Calcul en cours : lecture des API métier…' : gen.isError ? 'Échec de la génération' : gen.isSuccess ? 'Rapport généré' : 'Prêt';

  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1100, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Rapports" subtitle="Chiffres calculés par le serveur avec vos droits. Un rapport n'est visible que par son auteur et n'est envoyé à personne." />
      {tabs}

      <Card testID="report-form" style={{ gap: spacing.md }}>
        <Text variant="heading">Générer un rapport</Text>
        <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }} accessibilityRole="radiogroup">
          {KINDS.map((k) => <Button key={k.id} testID={`kind-${k.id}`} label={k.label} variant={kind === k.id ? 'primary' : 'secondary'} selected={kind === k.id} onPress={() => setKind(k.id)} />)}
        </View>
        <Text variant="caption" muted>{KINDS.find((k) => k.id === kind)!.hint}</Text>
        {kind === 'on_demand' ? (
          <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }} accessibilityRole="radiogroup">
            {PERIODS.map((p) => <Button key={p.id} testID={`period-${p.id}`} label={p.label} variant={period === p.id ? 'primary' : 'secondary'} selected={period === p.id} onPress={() => setPeriod(p.id)} />)}
          </View>
        ) : null}
        <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center', flexWrap: 'wrap' }}>
          <Button testID="report-generate" label="Générer le rapport" loading={gen.isPending} onPress={() => gen.mutate()} />
          <Badge testID="report-phase" label={phase} tone={gen.isError ? 'danger' : gen.isSuccess ? 'success' : gen.isPending ? 'info' : 'neutral'} />
        </View>
        <Text variant="caption" muted>Même période et mêmes filtres : le rapport existant est régénéré, jamais dupliqué.</Text>
        {gen.isError ? <ErrorState testID="report-error" message={describeError(gen.error)} correlationId={gen.error instanceof ApiError ? gen.error.correlationId : undefined} onRetry={() => gen.mutate()} /> : null}
      </Card>

      {openId ? (detail.isLoading ? <LoadingList rows={3} testID="report-loading" />
        : detail.isError ? <ErrorState testID="report-detail-error" message={describeError(detail.error)} onRetry={() => void detail.refetch()} />
        : detail.data ? <ReportView report={detail.data} /> : null) : null}

      {canSeeAuto ? <Automations canRun={canRunAuto} onDone={() => void qc.invalidateQueries({ queryKey: ['reports'] })} /> : null}

      <Card testID="report-history" style={{ gap: spacing.sm }}>
        <Text variant="heading">Vos derniers rapports</Text>
        {list.isLoading ? <LoadingList rows={2} /> : list.isError ? <ErrorState message={describeError(list.error)} onRetry={() => void list.refetch()} />
          : list.data && list.data.items.length === 0 ? <EmptyState title="Aucun rapport pour l'instant" hint="Générez-en un ci-dessus." />
          : list.data?.items.map((r) => (
            <View key={r.id} style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
              <Button testID={`open-report-${r.id.slice(0, 8)}`} variant="secondary" label={`${r.title} · ${r.period_label}`} onPress={() => setOpenId(r.id)} />
              <Text variant="caption" muted>généré le {formatDateTime(r.generated_at)}</Text>
              {r.complete === false ? <Badge label="incomplet" tone="warning" /> : null}
            </View>
          ))}
      </Card>
    </ScrollView>
  );
}

/** Deux familles de rapports : ceux de l'assistant (à la demande, personnels) et le rapport OFFICIEL hebdomadaire du chiffre d'affaires (pipeline, partagé). L'onglet de l'assistant reste celui par défaut. */
export default function ReportsPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const canRevenue = useAllowed('revenue.read');
  const [tab, setTab] = useState<'assistant' | 'weekly' | 'monthly'>('assistant');
  const tabs = canRevenue ? (
    <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }} accessibilityRole="tablist">
      <Button testID="report-tab-assistant" label="Rapports de l'assistant" variant={tab === 'assistant' ? 'primary' : 'secondary'} selected={tab === 'assistant'} onPress={() => setTab('assistant')} />
      <Button testID="report-tab-weekly" label="Chiffre d'affaires hebdomadaire" variant={tab === 'weekly' ? 'primary' : 'secondary'} selected={tab === 'weekly'} onPress={() => setTab('weekly')} />
      <Button testID="report-tab-monthly" label="Chiffre d'affaires mensuel" variant={tab === 'monthly' ? 'primary' : 'secondary'} selected={tab === 'monthly'} onPress={() => setTab('monthly')} />
    </View>
  ) : null;
  if (canRevenue && tab === 'monthly') {
    return (
      <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1100, width: '100%', alignSelf: 'center' }}>
        <PageHeader title="Rapports" subtitle="Chiffre d'affaires du mois, à partir des rapports hebdomadaires officiels." />
        {tabs}
        <MonthlyRevenuePanel />
      </ScrollView>
    );
  }
  if (canRevenue && tab === 'weekly') {
    return (
      <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1100, width: '100%', alignSelf: 'center' }}>
        <PageHeader title="Rapports" subtitle="Rapport officiel du chiffre d'affaires, calculé par le pipeline de données." />
        {tabs}
        <WeeklyRevenuePanel />
      </ScrollView>
    );
  }
  return <AssistantReports tabs={tabs} />;
}
