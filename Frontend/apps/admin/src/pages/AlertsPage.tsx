/**
 * Route « /alerts » : CENTRE D'ALERTES (ADR-033). Deux dimensions distinctes, jamais confondues : la CONDITION métier (active ou résolue, décidée par le moteur de la règle) et le
 * TRAITEMENT humain (non acquittée, acquittée, affectée, différée). Acquitter ne répare rien ; écarter une condition encore active est une dérogation de l'administration qui reste
 * visible. Liste filtrable, compteurs réels, détail avec historique et notifications, actions selon les droits du rôle ET du type (l'API renvoie `can_handle`), lien vers l'objet concerné,
 * abonnements d'équipe aux e-mails (administration). React Native pur : même code sur web, tablette et téléphone.
 */
import React, { useState } from 'react';
import { ScrollView, View } from 'react-native';
import { router } from 'expo-router';
import * as Crypto from 'expo-crypto';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, CollapsibleFilters, EmptyState, ErrorState, LoadingList, Notice, Text, TextField, formatDateTime, useLang, t } from '@reloop/ui';
import { colors, radii, spacing } from '@reloop/design-tokens';
import type { AlertIncidentDetail, AlertSubscriptionInput } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed } from '../services/queries';
import { EVENT_LABEL, HANDLING_LABEL, HANDLING_STATES, SEVERITY_LABEL, SEVERITY_TONE, TEAM_LABEL, TEAMS, TYPE_LABEL, TYPES, deferOptions, freshness, relatedRoute } from '../services/alerts';

const COUNTER_LABEL: Record<string, string> = { open: 'Ouvertes', unacknowledged: 'Non acquittées', acknowledged: 'Acquittées', assigned: 'Affectées', deferred: 'Différées', critical: 'Critiques', dismissed_while_active: 'Écartées, condition active', resolved: 'Résolues' };

function Detail({ id, onClose }: { id: number; onClose: () => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const [text, setText] = useState('');
  const [assignee, setAssignee] = useState('');
  const [team, setTeam] = useState<string | undefined>();
  const [reason, setReason] = useState('');
  const [deferHours, setDeferHours] = useState<number | null>(null);
  const q = useQuery({ queryKey: ['alert', id], queryFn: () => api.alertIncident(id), refetchInterval: 8000 });
  const act = useMutation({
    mutationFn: (v: { action: 'acknowledge' | 'assign' | 'comment' | 'defer' | 'dismiss'; body?: Record<string, unknown> }) => api.alertAction(id, v.action, v.body, v.action === 'comment' ? `ui-${Crypto.randomUUID()}` : undefined),
    onSuccess: (d: AlertIncidentDetail) => { qc.setQueryData(['alert', id], d); setText(''); setReason(''); setDeferHours(null); void qc.invalidateQueries({ queryKey: ['alerts'] }); },
  });
  if (q.isLoading) return <LoadingList rows={1} />;
  if (q.isError) return <ErrorState testID="alert-detail-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  const d = q.data!;
  const open = d.condition === 'ACTIVE';
  const route = relatedRoute(d.related as never);
  return (
    <Card testID="alert-detail" style={{ gap: spacing.md, flexGrow: 1, flexBasis: 400, maxWidth: '100%' }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap', alignItems: 'center' }}>
        <Text variant="heading" testID="alert-detail-title">{d.reference} · {TYPE_LABEL[d.type] ?? d.type}</Text>
        <Badge testID="alert-detail-severity" label={SEVERITY_LABEL[d.severity]} tone={SEVERITY_TONE[d.severity]} />
      </View>
      <Text testID="alert-detail-message">{d.message}</Text>
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        <Badge testID="alert-condition" label={open ? 'Condition active' : 'Condition résolue'} tone={open ? 'danger' : 'success'} />
        <Badge testID="alert-handling" label={HANDLING_LABEL[d.handling]} tone={d.handling === 'UNACKNOWLEDGED' ? 'warning' : 'info'} />
        {d.dismissed ? <Badge testID="alert-dismissed" label={d.dismissed.while_condition_active ? 'Écartée alors que la condition est active' : 'Écartée'} tone="neutral" /> : null}
      </View>
      <Text variant="small" muted>Ouverte le {formatDateTime(d.opened_at)} · {d.occurrences} occurrence{d.occurrences > 1 ? 's' : ''} · dernière {freshness(d.last_occurrence_at)} · moteur {d.engine === 'FLINK' ? 'Flink' : 'Spark'}</Text>
      {d.assignee || d.team ? <Text testID="alert-owner">Responsable : {d.assignee ?? '—'}{d.team ? ` (équipe ${TEAM_LABEL[d.team] ?? d.team})` : ''}</Text> : <Text muted>Aucun responsable.</Text>}
      {d.deferred_until && d.handling === 'DEFERRED' ? <Text variant="small" muted>Différée jusqu'au {formatDateTime(d.deferred_until)}.</Text> : null}
      {d.dismissed ? <Notice tone="warning" testID="alert-dismissed-note">Écartée par {d.dismissed.by} : « {d.dismissed.reason} ». {d.dismissed.while_condition_active ? 'La condition est toujours active : l\'alerte reste suivie.' : ''}</Notice> : null}
      {route ? <Button testID="alert-open-related" label={route.label} variant="secondary" onPress={() => router.navigate(route.href as never)} /> : null}

      {d.can_handle ? (
        <View style={{ gap: spacing.sm }} testID="alert-actions">
          {open && d.handling !== 'ACKNOWLEDGED' && d.handling !== 'ASSIGNED' ? <Button testID="alert-ack" label="Acquitter (ne répare rien)" loading={act.isPending} onPress={() => act.mutate({ action: 'acknowledge' })} /> : null}
          {open ? (
            <View style={{ gap: spacing.xs }}>
              <Text variant="heading">Affecter</Text>
              <TextField testID="alert-assignee" label="Personne (facultatif)" value={assignee} onChangeText={setAssignee} />
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="radiogroup" accessibilityLabel={t('Équipe')}>
                {TEAMS.map((t) => <Button key={t} testID={`alert-team-${t}`} label={TEAM_LABEL[t]} selected={team === t} variant={team === t ? 'primary' : 'secondary'} onPress={() => setTeam(team === t ? undefined : t)} />)}
              </View>
              <Button testID="alert-assign" label="Affecter" variant="secondary" disabled={!assignee.trim() && !team} loading={act.isPending}
                onPress={() => act.mutate({ action: 'assign', body: { assignee: assignee.trim() || undefined, team } })} />
            </View>
          ) : <Text variant="small" muted>La condition est résolue : plus rien à traiter, un commentaire reste possible.</Text>}
          {open ? (
            <View style={{ gap: spacing.xs }}>
              <Text variant="heading">Différer</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
                {deferOptions().map((o) => <Button key={o.hours} testID={`alert-defer-${o.hours}`} label={o.label} selected={deferHours === o.hours} variant={deferHours === o.hours ? 'primary' : 'ghost'} onPress={() => setDeferHours(o.hours)} />)}
              </View>
              <TextField testID="alert-defer-reason" label="Motif du report (obligatoire)" value={reason} onChangeText={setReason} />
              <Button testID="alert-defer" label="Différer le traitement" variant="secondary" disabled={!deferHours || !reason.trim()} loading={act.isPending}
                onPress={() => act.mutate({ action: 'defer', body: { until: new Date(Date.now() + (deferHours ?? 1) * 3_600_000).toISOString(), reason: reason.trim() } })} />
            </View>
          ) : null}
          <View style={{ gap: spacing.xs }}>
            <TextField testID="alert-comment" label="Commentaire" value={text} onChangeText={setText} multiline maxLength={500} />
            <Button testID="alert-comment-send" label="Ajouter le commentaire" variant="secondary" disabled={!text.trim()} loading={act.isPending} onPress={() => act.mutate({ action: 'comment', body: { text: text.trim() } })} />
          </View>
          {d.can_override && !d.dismissed ? (
            <View style={{ gap: spacing.xs }}>
              <Text variant="heading">Dérogation (administration)</Text>
              <Text variant="caption" muted>Écarter une alerte dont la condition est encore active ne la masque pas : elle reste visible, marquée « écartée », avec ce motif.</Text>
              <TextField testID="alert-dismiss-reason" label="Motif de la dérogation (obligatoire)" value={reason} onChangeText={setReason} />
              <Button testID="alert-dismiss" label="Écarter cette alerte" variant="ghost" disabled={!reason.trim()} loading={act.isPending} onPress={() => act.mutate({ action: 'dismiss', body: { reason: reason.trim() } })} />
            </View>
          ) : null}
          {act.isError ? <Notice tone="danger" testID="alert-error">{describeError(act.error)}</Notice> : null}
        </View>
      ) : <Text variant="small" muted testID="alert-readonly">Lecture seule : le traitement de ce type d'alerte est réservé à l'équipe responsable.</Text>}

      <View style={{ gap: spacing.xs }} testID="alert-history">
        <Text variant="heading">Historique</Text>
        {d.events.map((e) => (
          <View key={e.id} style={{ gap: 2 }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
              <Text style={{ flexShrink: 1 }}>{EVENT_LABEL[e.kind] ?? e.kind}</Text><Text variant="small" muted>{formatDateTime(e.occurred_at)}</Text>
            </View>
            <Text variant="caption" muted>{e.actor_role === 'system' ? 'moteur de la règle' : `${e.actor_role} · ${e.actor.slice(0, 8)}`}{e.comment ? ` · « ${e.comment} »` : ''}</Text>
          </View>
        ))}
      </View>
      {d.notifications ? (
        <View style={{ gap: spacing.xs }} testID="alert-notifications">
          <Text variant="heading">E-mails</Text>
          {d.notifications.length === 0 ? <Text muted>Aucun e-mail pour cet incident (aucun abonné concerné).</Text> : d.notifications.map((n) => (
            <Text key={n.id} variant="small">{`${n.recipient} · ${n.transition === 'OPENED' ? 'ouverture' : n.transition === 'RESOLVED' ? 'résolution' : 'rappel'} · ${n.status}${n.attempts > 1 ? ` (${n.attempts} tentatives)` : ''}${n.last_error && n.status !== 'SENT' ? ` · ${n.last_error}` : ''}`}</Text>
          ))}
        </View>
      ) : null}
      <Button testID="alert-detail-close" label="Fermer" variant="ghost" onPress={onClose} />
    </Card>
  );
}

function Subscriptions() {
  const api = useApi();
  const qc = useQueryClient();
  const allowed = useAllowed('alerts.subscriptions');
  const [email, setEmail] = useState('');
  const [team, setTeam] = useState('logistics');
  const [severity, setSeverity] = useState<'INFO' | 'WARNING' | 'CRITICAL'>('WARNING');
  const [types, setTypes] = useState<string[]>([]);
  const [remind, setRemind] = useState('');
  const list = useQuery({ queryKey: ['alert-subscriptions'], enabled: allowed, queryFn: () => api.alertSubscriptions() });
  const add = useMutation({
    mutationFn: () => {
      const body: AlertSubscriptionInput = { team: team as AlertSubscriptionInput['team'], email: email.trim(), min_severity: severity, notify_resolution: true };
      if (types.length) body.alert_types = types as NonNullable<AlertSubscriptionInput['alert_types']>;
      if (remind.trim()) body.remind_after_min = Number(remind);
      return api.createAlertSubscription(body);
    },
    onSuccess: () => { setEmail(''); setRemind(''); void qc.invalidateQueries({ queryKey: ['alert-subscriptions'] }); },
  });
  const toggle = useMutation({ mutationFn: (v: { id: number; active: boolean }) => api.setAlertSubscriptionActive(v.id, v.active), onSuccess: () => void qc.invalidateQueries({ queryKey: ['alert-subscriptions'] }) });
  if (!allowed) return null;
  return (
    <Card testID="alert-subscriptions" style={{ gap: spacing.md }}>
      <Text variant="heading">Abonnements aux e-mails d'alerte</Text>
      <Text variant="small" muted>Seules les adresses saisies ici reçoivent des e-mails : aucune adresse n'est inventée ni diffusée à tous. En développement, tout part vers le serveur de capture, jamais vers une vraie boîte.</Text>
      {list.isLoading ? <LoadingList rows={1} /> : list.isError ? <Text muted>Abonnements indisponibles.</Text> : list.data?.map((s) => (
        <View key={s.id} testID={`subscription-${s.id}`} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap', alignItems: 'center' }}>
          <Text style={{ flexShrink: 1 }}>{s.email} · {TEAM_LABEL[s.team] ?? s.team} · {s.alert_types?.map((t) => TYPE_LABEL[t] ?? t).join(', ') ?? 'tous les types'} · dès {SEVERITY_LABEL[s.min_severity as never] ?? s.min_severity}{s.remind_after_min ? ` · rappel ${s.remind_after_min} min` : ''}{s.synthetic ? ' · démonstration' : ''}</Text>
          <Button testID={`subscription-toggle-${s.id}`} label={s.active ? 'Désactiver' : 'Activer'} variant="ghost" onPress={() => toggle.mutate({ id: s.id, active: !s.active })} />
        </View>
      ))}
      <TextField testID="subscription-email" label="Adresse e-mail" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="radiogroup" accessibilityLabel={t('Équipe')}>
        {TEAMS.map((t) => <Button key={t} testID={`subscription-team-${t}`} label={TEAM_LABEL[t]} selected={team === t} variant={team === t ? 'primary' : 'secondary'} onPress={() => setTeam(t)} />)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t("Types d'alerte (aucun : tous)")}>
        {TYPES.map((t) => <Button key={t} testID={`subscription-type-${t}`} label={TYPE_LABEL[t]} selected={types.includes(t)} variant={types.includes(t) ? 'primary' : 'ghost'} onPress={() => setTypes((c) => c.includes(t) ? c.filter((x) => x !== t) : [...c, t])} />)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="radiogroup" accessibilityLabel={t('Sévérité minimale')}>
        {(['INFO', 'WARNING', 'CRITICAL'] as const).map((s) => <Button key={s} testID={`subscription-severity-${s}`} label={`Dès : ${SEVERITY_LABEL[s]}`} selected={severity === s} variant={severity === s ? 'primary' : 'ghost'} onPress={() => setSeverity(s)} />)}
      </View>
      <TextField testID="subscription-remind" label="Rappel si non acquittée, en minutes (5 à 1440, facultatif)" value={remind} onChangeText={setRemind} keyboardType="number-pad" />
      <Button testID="subscription-add" label="Ajouter l'abonnement" disabled={!email.trim()} loading={add.isPending} onPress={() => add.mutate()} />
      {add.isError ? <Notice tone="danger" testID="subscription-error">{describeError(add.error)}</Notice> : null}
    </Card>
  );
}

export default function AlertsPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const api = useApi();
  const allowed = useAllowed('alerts.read');
  const [state, setState] = useState<'open' | 'resolved' | undefined>('open');
  const [handling, setHandling] = useState<string | undefined>();
  const [type, setType] = useState<string | undefined>();
  const [severity, setSeverity] = useState<string | undefined>();
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number | null>(null);
  const q = useQuery({ queryKey: ['alerts', state, handling, type, severity, search, page], enabled: allowed, placeholderData: (p) => p, refetchInterval: 10_000,
    queryFn: () => api.alertIncidents({ state, handling, type, severity, q: search.trim() || undefined, page, pageSize: 10 }) });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  if (!allowed) return <View style={{ padding: spacing.lg }}><PageHeader title="Alertes" /><NoRight what="Le centre d'alertes est réservé aux rôles administrateur, logistique et analyste." /></View>;
  const counters = q.data?.counters ?? {};
  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1200, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Alertes" subtitle="Condition (décidée par le moteur) et traitement (décidé par l'équipe) sont distincts : acquitter ne répare rien." />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} testID="alert-counters" accessibilityRole="summary">
        {Object.keys(COUNTER_LABEL).map((k) => (
          <View key={k} testID={`counter-${k}`} style={{ backgroundColor: colors.surfaceAlt, borderRadius: radii.md, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, minWidth: 120 }}>
            <Text variant="title">{counters[k] ?? 0}</Text><Text variant="caption" muted>{COUNTER_LABEL[k]}</Text>
          </View>
        ))}
      </View>
      <CollapsibleFilters activeCount={(state !== 'open' ? 1 : 0) + (handling ? 1 : 0) + (type ? 1 : 0) + (severity ? 1 : 0) + (search.trim() ? 1 : 0)}>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Condition')}>
          <Button testID="alert-state-open" label="Conditions actives" selected={state === 'open'} variant={state === 'open' ? 'primary' : 'secondary'} onPress={() => { setState('open'); setPage(1); }} />
          <Button testID="alert-state-resolved" label="Résolues" selected={state === 'resolved'} variant={state === 'resolved' ? 'primary' : 'secondary'} onPress={() => { setState('resolved'); setPage(1); }} />
          <Button testID="alert-state-all" label="Toutes" selected={!state} variant={!state ? 'primary' : 'secondary'} onPress={() => { setState(undefined); setPage(1); }} />
        </View>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Traitement')}>
          <Button testID="alert-handling-all" label="Tout traitement" selected={!handling} variant={handling ? 'ghost' : 'primary'} onPress={() => { setHandling(undefined); setPage(1); }} />
          {HANDLING_STATES.map((h) => <Button key={h} testID={`alert-handling-${h}`} label={HANDLING_LABEL[h]} selected={handling === h} variant={handling === h ? 'primary' : 'ghost'} onPress={() => { setHandling(h); setPage(1); }} />)}
        </View>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Type et sévérité')}>
          <Button testID="alert-type-all" label="Tous types" selected={!type} variant={type ? 'ghost' : 'primary'} onPress={() => { setType(undefined); setPage(1); }} />
          {TYPES.map((t) => <Button key={t} testID={`alert-type-${t}`} label={TYPE_LABEL[t]} selected={type === t} variant={type === t ? 'primary' : 'ghost'} onPress={() => { setType(t); setPage(1); }} />)}
          {(['CRITICAL', 'WARNING', 'INFO'] as const).map((s) => <Button key={s} testID={`alert-severity-${s}`} label={SEVERITY_LABEL[s]} selected={severity === s} variant={severity === s ? 'primary' : 'ghost'} onPress={() => { setSeverity(severity === s ? undefined : s); setPage(1); }} />)}
        </View>
        <TextField testID="alert-search" label="Rechercher (référence, objet, message, responsable)" value={search} onChangeText={(v) => { setSearch(v); setPage(1); }} />
      </CollapsibleFilters>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg, alignItems: 'flex-start' }}>
        <View style={{ flexGrow: 2, flexBasis: 420, maxWidth: '100%', gap: spacing.sm }}>
          {q.isLoading ? <LoadingList testID="alerts-loading" />
            : q.isError ? <ErrorState testID="alerts-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
            : q.data?.items.length === 0 ? <EmptyState testID="alerts-empty" title="Aucune alerte" hint="Aucune alerte ne correspond au filtre. Une alerte naît quand le moteur d'une règle constate une condition (stock bas, saturation, échecs de paiement, pic de commandes)." /> : (
            <>
              <Text variant="small" muted testID="alerts-count">{`${q.data?.total} alerte${(q.data?.total ?? 0) > 1 ? 's' : ''} · page ${page} sur ${pages}`}</Text>
              {q.data?.items.map((a) => (
                <Card key={a.id} testID={`alert-row-${a.id}`} accessibilityLabel={t(`Alerte ${a.reference}`)} onPress={() => setSelected(a.id)} style={{ gap: spacing.xs, borderColor: selected === a.id ? colors.accent : colors.border }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                    <Text variant="heading">{a.reference} · {TYPE_LABEL[a.type] ?? a.type}</Text><Badge label={SEVERITY_LABEL[a.severity]} tone={SEVERITY_TONE[a.severity]} />
                  </View>
                  <Text variant="small" numberOfLines={2}>{a.message}</Text>
                  <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
                    <Badge label={a.condition === 'ACTIVE' ? 'Condition active' : 'Résolue'} tone={a.condition === 'ACTIVE' ? 'danger' : 'success'} />
                    <Badge label={HANDLING_LABEL[a.handling]} tone={a.handling === 'UNACKNOWLEDGED' ? 'warning' : 'info'} />
                    {a.dismissed ? <Badge label="Écartée" tone="neutral" /> : null}
                    <Text variant="caption" muted>{a.occurrences} occurrence{a.occurrences > 1 ? 's' : ''} · {freshness(a.last_occurrence_at)}{a.assignee || a.team ? ` · ${a.assignee ?? TEAM_LABEL[a.team ?? ''] ?? a.team}` : ''}</Text>
                  </View>
                </Card>
              ))}
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                <Button testID="alerts-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((p) => p - 1)} />
                <Text variant="small" muted>Page {page} / {pages}</Text>
                <Button testID="alerts-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((p) => p + 1)} />
              </View>
            </>
          )}
        </View>
        {selected !== null ? <Detail id={selected} onClose={() => setSelected(null)} /> : null}
      </View>
      <Subscriptions />
    </ScrollView>
  );
}
