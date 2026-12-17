/** Route « /observability » : santé de chaque service, circuits, sagas ouvertes, état du pipeline de données (onglet 5). */
import React from 'react';
import { Linking, ScrollView, View } from 'react-native';
import { useQueries, useQuery } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, ErrorState, LoadingList, Text, Unavailable, formatDateTime, useLang } from '@reloop/ui';
import { config } from '../api/config';
import { colors, spacing } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed, usePipelineStatus } from '../services/queries';

const SERVICES = [
  { id: 'orders', label: 'Service commandes' }, { id: 'inventory', label: 'Service stock' },
  { id: 'payment', label: 'Service paiement' }, { id: 'catalog', label: 'Service catalogue' }, { id: 'insights', label: 'Service indicateurs' }, { id: 'repairs', label: 'Service réparations' },
] as const;

export default function ObservabilityPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const api = useApi();
  const canWh = useAllowed('warehouses.read');
  const canStock = useAllowed('stock.read');
  const canOrders = useAllowed('orders.read');
  const canDiag = useAllowed('diagnostics.read');
  const canInsights = useAllowed('insights.read');
  const pipeline = usePipelineStatus();
  const allowed = canWh || canStock || canOrders || canDiag;

  const health = useQueries({
    queries: SERVICES.map((s) => ({
      queryKey: ['health', s.id], enabled: allowed, refetchInterval: 15_000, retry: false,
      queryFn: async () => ({ ...(await api.serviceHealth(s.id)), checkedAt: new Date().toISOString() }),
    })),
  });
  const diag = useQuery({ queryKey: ['diagnostics'], enabled: canDiag, refetchInterval: 15_000, retry: false, queryFn: () => api.diagnostics() });

  if (!allowed) return <View style={{ padding: spacing.lg }}><PageHeader title="Observabilité" /><NoRight what="L'observabilité est réservée au personnel autorisé." /></View>;

  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1200, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Observabilité" subtitle="État réel des services et du pipeline de données, vérifié à travers l'API gateway. Les métriques détaillées sont dans Grafana." />

      <Text variant="heading">Santé des services</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
        {SERVICES.map((s, i) => {
          const h = health[i];
          return (
            <Card key={s.id} testID={`health-${s.id}`} style={{ flexGrow: 1, flexBasis: 230, maxWidth: '100%', gap: spacing.xs }}>
              <Text variant="heading">{s.label}</Text>
              {h.isLoading ? <Badge label="Vérification…" tone="neutral" /> : h.isError ? (
                <>
                  <Badge testID={`health-${s.id}-status`} label="Indisponible" tone="danger" />
                  <Text variant="small" muted>{describeError(h.error)}</Text>
                </>
              ) : (
                <>
                  <Badge testID={`health-${s.id}-status`} label={h.data?.status === 'UP' ? 'En service' : `État : ${h.data?.status}`} tone={h.data?.status === 'UP' ? 'success' : 'warning'} />
                  <Text variant="caption" muted>Vérifié le {h.data ? formatDateTime(h.data.checkedAt) : '—'}</Text>
                </>
              )}
            </Card>
          );
        })}
      </View>

      <Text variant="heading">Résilience et Sagas</Text>
      {!canDiag ? <NoRight what="Les disjoncteurs et les Sagas ouvertes sont réservés à l'administrateur." /> : diag.isLoading ? <LoadingList rows={2} /> : diag.isError ? (
        <ErrorState testID="diag-error" message={describeError(diag.error)} correlationId={diag.error instanceof ApiError ? diag.error.correlationId : undefined} onRetry={() => void diag.refetch()} />
      ) : (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md, alignItems: 'flex-start' }}>
          <Card testID="circuits" style={{ flexGrow: 1, flexBasis: 300, maxWidth: '100%', gap: spacing.sm }}>
            <Text variant="heading">Disjoncteurs (Resilience4j)</Text>
            {Object.entries(diag.data?.circuits ?? {}).length === 0 ? <Text muted>Aucun disjoncteur enregistré.</Text> : Object.entries(diag.data?.circuits ?? {}).map(([name, state]) => (
              <View key={name} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
                <Text>{name}</Text>
                <Badge testID={`circuit-${name}`} label={state === 'CLOSED' ? 'Fermé (normal)' : state === 'OPEN' ? 'Ouvert (appels coupés)' : state === 'HALF_OPEN' ? 'Semi-ouvert (test)' : state} tone={state === 'CLOSED' ? 'success' : state === 'OPEN' ? 'danger' : 'warning'} />
              </View>
            ))}
          </Card>
          <Card testID="open-sagas" style={{ flexGrow: 1, flexBasis: 300, maxWidth: '100%', gap: spacing.sm }}>
            <Text variant="heading">Sagas non terminées</Text>
            {(diag.data?.open_sagas ?? []).length === 0 ? <Text muted testID="open-sagas-empty">Aucune Saga en attente : toutes les commandes sont réglées ou compensées.</Text> : diag.data?.open_sagas.slice(0, 20).map((s, i) => (
              <View key={i} style={{ gap: 2 }}>
                <Text>Commande n° {String(s.order_id ?? '?')} · {String(s.state ?? '?')}</Text>
                <Text variant="caption" muted>{s.next_action ? `Prochaine action : ${String(s.next_action)}` : 'Aucune action planifiée'}{s.last_error ? ` · ${String(s.last_error)}` : ''}</Text>
              </View>
            ))}
          </Card>
        </View>
      )}

      <Text variant="heading">Pipeline de données</Text>
      {!canInsights ? <NoRight what="L'état du pipeline est réservé aux rôles administrateur, catalogue, analyste et logistique." /> : pipeline.isLoading ? <LoadingList rows={1} /> : pipeline.isError ? (
        <Unavailable testID="pipeline-unavailable" what="État du pipeline" why={`${describeError(pipeline.error)} (profil « data » de Docker Compose requis).`} />
      ) : (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }} testID="pipeline-table">
          {Object.entries(pipeline.data?.pipelines ?? {}).map(([name, p]) => (
            <Card key={name} testID={`pipeline-${name}`} style={{ flexGrow: 1, flexBasis: 230, maxWidth: '100%', gap: spacing.xs }}>
              <Text variant="heading">{({ raw: 'Copie brute (raw)', process: 'Validation et déduplication', windows: 'Fenêtres de 1 minute', stock: 'Niveaux de stock' } as Record<string, string>)[name] ?? name}</Text>
              <Badge testID={`pipeline-${name}-status`} label={p.stale ? 'Arrêté ou bloqué' : 'En fonctionnement'} tone={p.stale ? 'danger' : 'success'} />
              <Text variant="caption" muted>{`Dernier signe de vie : il y a ${p.age_seconds === null ? '—' : Math.round(p.age_seconds)} s`}</Text>
              {p.last_batch_id >= 0 ? <Text variant="caption" muted>{`Dernier lot n° ${p.last_batch_id} (${formatDateTime(p.processed_at)})`}</Text> : <Text variant="caption" muted>Aucun lot de données traité.</Text>}
              {name === 'process' ? <Text variant="small">{`${p.events_valid} valides · ${p.events_invalid} quarantaine · ${p.events_duplicate} doublons · ${p.events_late} en retard`}</Text> : null}
            </Card>
          ))}
        </View>
      )}

      <Text variant="heading">Métriques et traces détaillées</Text>
      <Card testID="grafana-card" style={{ gap: spacing.sm }}>
        <Text>Latence, erreurs, retard Kafka, débit, mémoire et traces distribuées sont dans Grafana (tableaux « Santé des services » et « Flux de données », traces via Tempo). Cette page n'en copie aucune valeur.</Text>
        <Text variant="caption" muted>Grafana fait partie du profil « observability » de Docker Compose : si le lien ne répond pas, cette pile n'est pas démarrée.</Text>
        <View style={{ flexDirection: 'row', gap: spacing.md, flexWrap: 'wrap' }}>
          <Button testID="grafana-services" label="Santé des services (Grafana)" variant="secondary" onPress={() => void Linking.openURL(`${config.grafanaUrl}/d/reloop-services`)} />
          <Button testID="grafana-data" label="Flux de données (Grafana)" variant="secondary" onPress={() => void Linking.openURL(`${config.grafanaUrl}/d/reloop-data`)} />
          <Button testID="grafana-explore" label="Traces (Grafana Explore)" variant="secondary" onPress={() => void Linking.openURL(`${config.grafanaUrl}/explore`)} />
        </View>
      </Card>
      <Button label="Actualiser maintenant" variant="secondary" onPress={() => { health.forEach((h) => void h.refetch()); if (canDiag) void diag.refetch(); void pipeline.refetch(); }} />
    </ScrollView>
  );
}
