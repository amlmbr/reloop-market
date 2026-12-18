/** Tableau de bord de la vue d'ensemble : KPI avec variation, courbe, répartition, entonnoir, carte de chaleur, stock, alertes et pipeline, tous lus dans les API. */
import React, { useMemo, useRef, useState } from 'react';
import { View } from 'react-native';
import { ApiError, describeError } from '@reloop/api-client';
import Animated, { FadeIn, useReducedMotion } from 'react-native-reanimated';
import { AreaChart, Badge, Button, Card, ChartCard, CountUp, DeltaPill, Donut, EmptyState, ErrorState, FunnelBars, Heatmap, LoadingList, Notice, RingGauge, Sparkline, Text, Unavailable, chartPalette, formatDateTime, formatMoney, useBreakpoint, t } from '@reloop/ui';
import { colors, motion, orderStatus, radii, spacing, decimal } from '@reloop/design-tokens';
import { NoRight, PageHeader } from '../components/Shell';
import { router } from 'expo-router';
import { PAID_STATUSES, useAllStock, useAllowed, useLiveAlerts, useMatchedRepairs, useOrdersInPeriod, usePipelineStatus, useRepairsOverview, useWarehouses } from '../services/queries';
import { classifyBlock, inWindow, periodOf, periodText, periodWindow, recentRepairs, todoItems, windowIso, type SourceState } from '../services/overview';
import { Arrive, FreshnessBar, KpiTile, OverviewSkeleton, PeriodSwitch, RecentRepairsCard, TodoCard } from './OverviewBlocks';
import { bucketOrders, delta, formatDelta, funnel, heatmap, kpis, splitPeriods, statusDistribution } from '../services/analytics';

const STATUS_COLOR: Record<string, string> = {
  PAID: '#0F6B4F', DELIVERED: '#047857', SHIPPED: '#0369A1', PREPARING: '#0E7490', PAYMENT_PENDING: '#B45309', PENDING: '#B45309', STOCK_RESERVED: '#7C3AED',
  PAYMENT_FAILED: '#BE123C', CANCELLED: '#475569', COMPENSATION_PENDING: '#B45309', CANCELLING: '#B45309',
};
const eur = (n: number) => formatMoney(Math.round(n));

function KpiCard({ id, label, value, display, definition, change, inverse, spark, color }: {
  id: string; label: string; value: number | null; display: (n: number) => string; definition: string; change?: number | null; inverse?: boolean; spark?: number[]; color: string;
}) {
  return (
    <Card testID={`kpi-${id}`} style={{ flexGrow: 1, flexBasis: 230, maxWidth: '100%', minWidth: 220, gap: spacing.sm, padding: spacing.lg, borderTopWidth: 3, borderTopColor: color }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.sm }}>
        <Text variant="small" muted>{label}</Text>
        {change !== undefined ? <DeltaPill value={change} text={formatDelta(change)} inverse={inverse} /> : null}
      </View>
      {value === null ? <Text variant="title" testID={`kpi-${id}-value`}>—</Text> : <CountUp value={value} format={display} testID={`kpi-${id}-value`} />}
      {spark && spark.length > 1 ? <Sparkline values={spark} color={color} height={38} /> : <View style={{ height: 38 }} />}
      <Text variant="caption" muted>{definition}</Text>
    </Card>
  );
}

export function Dashboard() {
  const reduce = useReducedMotion();
  const phone = useBreakpoint() === 'phone';
  const [hours, setHours] = useState<number>(24 * 30); // le jeu de démonstration couvre ~30 jours : une période de 24 h serait vide
  const [metric, setMetric] = useState<'orders' | 'revenue'>('orders'); // une seule grandeur par courbe : deux échelles sur un même axe aplatiraient la plus petite
  const canOrders = useAllowed('orders.read');
  const canStock = useAllowed('stock.read');
  const canWh = useAllowed('warehouses.read');
  const canInsights = useAllowed('insights.read');
  const canRepairs = useAllowed('repairs.read');
  const orders = useOrdersInPeriod(hours * 2); // 2 × la période : la seconde moitié sert de comparaison
  const stock = useAllStock();
  const warehouses = useWarehouses();
  const live = useLiveAlerts();
  const pipeline = usePipelineStatus();
  const repairs = useRepairsOverview();

  // Les chiffres affichés sont ceux de la période de la DONNÉE reçue (`orders.data.hours`) : pendant un changement de période, l'ancienne vue reste en place (atténuée).
  const dataHours = orders.data?.hours ?? hours;
  const stale = orders.isPlaceholderData;
  const now = orders.data ? Date.parse(orders.data.fetchedAt) : Date.now();
  const split = useMemo(() => (orders.data ? splitPeriods(orders.data.orders, dataHours, now) : { current: [], previous: [] }), [orders.data, dataHours, now]);
  const cur = useMemo(() => kpis(split.current), [split]);
  const prev = useMemo(() => kpis(split.previous), [split]);
  const buckets = useMemo(() => bucketOrders(split.current, dataHours, now), [split, dataHours, now]);
  const dist = useMemo(() => statusDistribution(split.current), [split]);
  const steps = useMemo(() => funnel(split.current), [split]);
  const heat = useMemo(() => heatmap(split.current), [split]);

  const byProduct = new Map<number, number>();
  stock.data?.items.forEach((l) => byProduct.set(l.product_id, (byProduct.get(l.product_id) ?? 0) + l.quantity_available));
  const outOfStock = [...byProduct.values()].filter((v) => v <= 0).length;
  const stockoutRate = byProduct.size ? (outOfStock / byProduct.size) * 100 : null;
  const lowLines = (stock.data?.items ?? []).filter((l) => l.is_low).sort((a, b) => a.quantity_available - b.quantity_available);
  const saturated = (warehouses.data ?? []).filter((w) => w.status === 'SATURATION_PROCHE');
  const latest = [orders.data?.fetchedAt, stock.data?.fetchedAt, repairs.data?.fetchedAt].filter(Boolean).sort().pop();
  const hourly = dataHours <= 48;
  const period = periodOf(hours);

  // ---- premier chargement : un squelette, puis les cartes arrivent UNE fois (ni période ni actualisation ne rejouent l'arrivée) ----
  const loadedOnce = useRef(false);
  const settled = !(canOrders && orders.isLoading) && !(canRepairs && repairs.isLoading) && !(canStock && stock.isLoading);
  if (settled) loadedOnce.current = true;
  const showSkeleton = !loadedOnce.current;
  const refreshing = (orders.isFetching || repairs.isFetching || stock.isFetching) && !showSkeleton;

  // ---- états des blocs ----
  const ordersErr = orders.isError && !orders.data;
  const ordersState = classifyBlock({ allowed: canOrders, loading: orders.isLoading, error: ordersErr, sourceCount: orders.data ? split.current.length : null, value: cur.orders });
  const revenueState = classifyBlock({ allowed: canOrders, loading: orders.isLoading, error: ordersErr, sourceCount: orders.data ? split.current.length : null, value: cur.revenue });
  const stockState = classifyBlock({ allowed: canStock, loading: stock.isLoading, error: stock.isError && !stock.data, sourceCount: stock.data ? stock.data.items.length : null, value: lowLines.length });
  const repairsState = classifyBlock({ allowed: canRepairs, loading: repairs.isLoading, error: repairs.isError && !repairs.data, sourceCount: repairs.data ? repairs.data.total : null, value: repairs.data?.open ?? null });
  const recentState = classifyBlock({ allowed: canRepairs, loading: repairs.isLoading, error: repairs.isError && !repairs.data, sourceCount: repairs.data ? 1 : null, value: 1 });

  // ---- À traiter : chaque ligne ouvre la vue filtrée correspondante ----
  // Fenêtre RÉELLEMENT affichée (celle des chiffres reçus) : le compte des paiements refusés et les liens vers les commandes utilisent ses bornes EXACTES, demi-ouvertes [from, to[.
  const win = periodWindow(dataHours, now);
  const failedCount = (orders.data?.orders ?? []).filter((o) => o.status === 'PAYMENT_FAILED' && inWindow(Date.parse(o.created_at), win)).length;
  const src = <T,>(allowed: boolean, q: { isLoading: boolean; isError: boolean; data?: unknown; error: unknown }, value: () => T): SourceState<T> =>
    !allowed ? { state: 'denied' } : q.isError && !q.data ? { state: 'unavailable', why: describeError(q.error) } : q.data ? { state: 'ok', value: value() } : { state: 'loading' };
  const todo = todoItems({
    hours: dataHours, now,
    stock: src(canStock, stock, () => ({ low: lowLines.length, zero: lowLines.filter((l) => l.quantity_available <= 0).length })),
    repairs: src(canRepairs, repairs, () => ({ byStatus: repairs.data!.byStatus })),
    payments: src(canOrders, orders, () => ({ failed: failedCount })),
    saturated: src(canWh, warehouses, () => ({ names: saturated.map((w) => w.name) })),
  });
  const todoLoading = [canStock && stock.isLoading, canRepairs && repairs.isLoading, canOrders && orders.isLoading, canWh && warehouses.isLoading].some(Boolean);
  const recent = recentRepairs(repairs.data?.items ?? [], hours, now);
  const retryAll = () => { void orders.refetch(); void stock.refetch(); void repairs.refetch(); void warehouses.refetch(); };
  const cause = (q: { error: unknown }) => describeError(q.error);
  const tile = { flexGrow: 1, flexBasis: 230, minWidth: 220, maxWidth: '100%' } as const;

  return (
    <>
      <PageHeader title="Vue d'ensemble" subtitle={phone ? undefined : "Activité de l'atelier : commandes, dossiers de réparation et stock, lus en direct dans les API. Aucune valeur n'est écrite à la main."}
        right={phone ? undefined : <PeriodSwitch hours={hours} onChange={setHours} />} />
      {phone ? <PeriodSwitch hours={hours} onChange={setHours} fill /> : null}
      <View style={{ gap: spacing.xs }}>
        <Text variant="small" testID="dash-period" style={{ fontWeight: '600' }}>Période : {period.long}{phone ? '' : ` · ${periodText(dataHours, now)}`}{stale ? ' (mise à jour en cours)' : ''}</Text>
        <FreshnessBar readAt={latest} periodText={periodText(dataHours, now)} refreshing={refreshing} partial={orders.data?.partial} compact={phone} />
      </View>

      {showSkeleton ? <OverviewSkeleton /> : (
        <>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
            <Arrive index={0} style={tile}>
              <KpiTile id="orders" icon="cart-outline" label="Commandes" state={ordersState} value={cur.orders} display={(n) => String(Math.round(n))} change={delta(cur.orders, prev.orders)} changeText={formatDelta(delta(cur.orders, prev.orders))}
                emptyText={`Aucune commande ${periodText(dataHours, now)}.`} unavailableWhy={orders.error ? cause(orders) : undefined} onRetry={() => void orders.refetch()}
                deniedText="Réservé aux rôles administrateur, analyste, logistique et commercial." href={{ pathname: '/orders', params: windowIso(dataHours, now) }} hrefLabel="Voir les commandes" />
            </Arrive>
            <Arrive index={1} style={tile}>
              <KpiTile id="revenue" icon="cash-outline" label="Chiffre d'affaires payé" state={revenueState} value={cur.revenue} display={eur} change={delta(cur.revenue, prev.revenue)} changeText={formatDelta(delta(cur.revenue, prev.revenue))}
                emptyText="Aucune commande sur la période, donc aucun chiffre." zeroText="Aucune commande payée sur la période" caption={orders.data?.partial ? 'PARTIEL : limite de lecture atteinte' : 'Commandes payées, préparées, expédiées, livrées'}
                unavailableWhy={orders.error ? cause(orders) : undefined} onRetry={() => void orders.refetch()} deniedText="Réservé aux rôles administrateur, analyste, logistique et commercial." />
            </Arrive>
            <Arrive index={2} style={tile}>
              <KpiTile id="repairs" icon="construct-outline" label="Réparations ouvertes" state={repairsState} value={repairs.data?.open ?? null} display={(n) => String(Math.round(n))}
                emptyText="Aucun dossier de réparation enregistré." zeroText="Aucun dossier ouvert" caption="État actuel (hors période)" unavailableWhy={repairs.error ? cause(repairs) : undefined} onRetry={() => void repairs.refetch()}
                deniedText="Réservé aux rôles administrateur, commercial, logistique et analyste." href={{ pathname: '/repairs' }} hrefLabel="Voir les réparations" />
            </Arrive>
            <Arrive index={3} style={tile}>
              <KpiTile id="stock" icon="cube-outline" label="Alertes de stock" state={stockState} value={lowLines.length} display={(n) => String(Math.round(n))}
                emptyText="Aucune ligne de stock lue." zeroText="Aucune référence sous son seuil" caption="Références sous le seuil de réapprovisionnement (état actuel)" unavailableWhy={stock.error ? cause(stock) : undefined} onRetry={() => void stock.refetch()}
                deniedText="Réservé aux rôles administrateur, catalogue, analyste et logistique." href={{ pathname: '/logistics', params: { section: 'stock', low: '1' } }} hrefLabel="Voir le stock concerné" />
            </Arrive>
          </View>

          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md, alignItems: 'stretch' }}>
            <Arrive index={4} style={{ flexGrow: 3, flexBasis: 480, maxWidth: '100%' }}>
              <ChartCard title={`Évolution des commandes ${hourly ? 'par heure' : 'par jour'}`} subtitle="Europe/Paris — touchez ou survolez un point pour le détail" style={{ flex: 1 }}
                right={canOrders ? <View style={{ flexDirection: 'row', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Grandeur affichée')}>
                  <Button testID="metric-orders" label="Commandes" variant={metric === 'orders' ? 'primary' : 'secondary'} onPress={() => setMetric('orders')} style={{ minHeight: 40 }} />
                  <Button testID="metric-revenue" label="Chiffre d'affaires" variant={metric === 'revenue' ? 'primary' : 'secondary'} onPress={() => setMetric('revenue')} style={{ minHeight: 40 }} />
                </View> : undefined}>
                {/* Emprise fixe : la place du graphique est conservée pendant un changement de période ; le nouveau tracé apparaît en fondu court (clé = période reçue + grandeur, pas l'actualisation). */}
                <View style={{ minHeight: 300 }} aria-busy={stale} testID="chart-area">
                  {!canOrders ? <NoRight what="Les commandes sont réservées aux rôles administrateur, analyste, logistique et commercial." /> : ordersErr ? (
                    <ErrorState testID="overview-error" message={describeError(orders.error)} correlationId={orders.error instanceof ApiError ? orders.error.correlationId : undefined} onRetry={() => void orders.refetch()} />
                  ) : (
                    <Animated.View key={`chart-${dataHours}-${metric}`} entering={reduce ? undefined : FadeIn.duration(motion.panel)} style={{ opacity: stale ? 0.5 : 1 }}>
                      {buckets.every((b) => b.orders === 0) ? (
                        <EmptyState testID="orders-chart-empty" title="Aucune commande sur cette période" hint={`Période sans données : ${periodText(dataHours, now)}. Ce n'est pas un zéro mesuré : aucune commande n'existe sur cette fenêtre.`}
                          action={dataHours < 24 * 30 ? <Button testID="period-widen" label="Élargir à 30 jours" variant="secondary" onPress={() => setHours(24 * 30)} /> : undefined} />
                      ) : (
                        <AreaChart testID="orders-chart" ariaLabel={`${metric === 'orders' ? 'Commandes' : "Chiffre d'affaires payé"} ${hourly ? 'par heure' : 'par jour'}`} labels={buckets.map((b) => b.label)}
                          series={metric === 'orders'
                            ? [{ id: 'orders', label: 'Commandes', color: chartPalette[0], values: buckets.map((b) => b.orders) }]
                            : [{ id: 'revenue', label: "Chiffre d'affaires payé", color: chartPalette[1], values: buckets.map((b) => b.revenue / 100), format: (n) => eur(n * 100) }]} />
                      )}
                    </Animated.View>
                  )}
                </View>
              </ChartCard>
            </Arrive>
            <Arrive index={5} style={{ flexGrow: 1, flexBasis: 340, maxWidth: '100%' }}>
              <TodoCard items={todo.items} unavailable={todo.unavailable} loading={todoLoading} onRetry={retryAll} />
            </Arrive>
          </View>

          <Arrive index={6}>
            <RecentRepairsCard state={recentState} items={recent} totalAll={repairs.data?.total ?? 0} periodLong={period.long} widenable={hours < 24 * 30} onWiden={() => setHours(24 * 30)}
              unavailableWhy={repairs.error ? cause(repairs) : undefined} onRetry={() => void repairs.refetch()} deniedText="Réservé aux rôles administrateur, commercial, logistique et analyste." />
          </Arrive>

          <Text variant="heading" style={{ marginTop: spacing.sm }}>Analyse détaillée</Text>
          {orders.data?.partial ? <Notice tone="warning" testID="partial-notice">Données PARTIELLES : la limite de lecture (1 500 commandes) est atteinte ; les totaux ci-dessous sont des minorants.</Notice> : null}
          {canOrders && !ordersErr ? (
            <>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
                <KpiCard id="average" label="Panier moyen" value={cur.average} display={eur} change={cur.average !== null && prev.average !== null ? delta(cur.average, prev.average) : null} color={chartPalette[2]}
                  definition="CA payé ÷ nombre de commandes payées (— si aucune)." />
                {canStock ? <KpiCard id="stockout" label="Taux de rupture" value={stockoutRate} display={(n) => `${decimal(n.toFixed(1))} %`} color={chartPalette[3]}
                  definition={`Références dont le disponible total (physique − réservé) est nul, sur ${byProduct.size} références en stock.`} /> : null}
              </View>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md, alignItems: 'stretch' }}>
                <ChartCard title="Répartition par statut" subtitle="Commandes de la période" style={{ flexGrow: 1, flexBasis: 320, maxWidth: '100%' }} testID="status-donut">
                  {dist.length === 0 ? <Text muted>Aucune commande.</Text> : (
                    <Donut centerValue={String(cur.orders)} centerLabel="commandes"
                      slices={dist.map((d) => ({ label: orderStatus[d.status]?.label ?? d.status, value: d.count, color: STATUS_COLOR[d.status] ?? chartPalette[7] }))} />
                  )}
                </ChartCard>
                <ChartCard title="Entonnoir de traitement" subtitle="Part des commandes créées qui ont atteint chaque étape" style={{ flexGrow: 1, flexBasis: 340, maxWidth: '100%' }} testID="funnel">
                  <FunnelBars steps={steps} />
                </ChartCard>
              </View>
              <ChartCard title="Affluence par jour et par heure" subtitle="Commandes créées sur la période (Europe/Paris)" style={{ maxWidth: '100%' }} testID="heatmap">
                <Heatmap rows={heat.rows} cols={heat.cols} cells={heat.cells} max={heat.max} ariaLabel="Affluence des commandes par jour de la semaine et par heure" />
              </ChartCard>
            </>
          ) : null}

          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md, alignItems: 'flex-start' }}>
            <Card testID="warehouse-gauges" style={{ flexGrow: 2, flexBasis: 420, maxWidth: '100%', gap: spacing.md, padding: spacing.lg }}>
              <Text variant="heading">Remplissage des entrepôts</Text>
              {!canWh ? <NoRight what="Les entrepôts sont réservés aux rôles administrateur, analyste et logistique." /> : warehouses.isLoading ? <LoadingList rows={1} /> : (
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.xl, justifyContent: 'space-around' }}>
                  {(warehouses.data ?? []).map((w) => <RingGauge key={w.id} testID={`gauge-${w.code}`} value={w.fill_rate_pct} label={w.name} sublabel={`${w.used_units} / ${w.capacity_units} unités`} />)}
                </View>
              )}
            </Card>
            <Card testID="low-stock" style={{ flexGrow: 1, flexBasis: 320, maxWidth: '100%', gap: spacing.sm, padding: spacing.lg }}>
              <Text variant="heading">Références faibles</Text>
              {!canStock ? <NoRight what="Le stock est réservé aux rôles administrateur, catalogue, analyste et logistique." /> : stock.isLoading ? <LoadingList rows={2} /> : lowLines.length === 0 ? <Text muted>Aucune référence sous son seuil.</Text> : lowLines.slice(0, 8).map((l) => (
                <View key={`${l.product_id}-${l.warehouse_id}`} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, alignItems: 'center' }}>
                  <Text>Réf. {l.product_id} · entrepôt {l.warehouse_id}</Text>
                  <Badge label={`${l.quantity_available} dispo (seuil ${l.reorder_threshold})`} tone={l.quantity_available === 0 ? 'danger' : 'warning'} />
                </View>
              ))}
            </Card>
          </View>

          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md, alignItems: 'flex-start' }}>
            <Card testID="alerts" style={{ flexGrow: 1, flexBasis: 380, maxWidth: '100%', gap: spacing.sm, padding: spacing.lg }}>
              <Text variant="heading">Alertes</Text>
              {!canWh ? <NoRight what="Les entrepôts sont réservés aux rôles administrateur, analyste et logistique." /> : warehouses.isLoading ? <LoadingList rows={1} /> : saturated.length === 0 ? <Text muted>Aucun entrepôt au-dessus de 90 %.</Text> : saturated.map((w) => (
                <Notice key={w.id} tone="warning" testID={`alert-saturation-${w.code}`}>{`${w.name} : ${decimal(w.fill_rate_pct.toString())} % rempli (seuil 90 %).`}</Notice>
              ))}
              <View style={{ gap: spacing.sm }} testID="live-alerts">
                <Text variant="small" muted>Alertes en direct (pipeline Kafka → Spark)</Text>
                {!canInsights ? <Text variant="caption" muted>Réservées aux rôles administrateur, catalogue, analyste et logistique.</Text> : live.isLoading ? <LoadingList rows={1} />
                  : live.isError ? <Unavailable testID="alerts-realtime-unavailable" what="Alertes en direct" why={`${describeError(live.error)} (profil « data » de Docker Compose requis : insights-service, Spark, Kafka).`} />
                  : live.data?.items.length === 0 ? <Text muted testID="live-alerts-empty">Aucune alerte active.</Text>
                  : live.data?.items.slice(0, 8).map((a) => (
                    <Notice key={a.id} tone={a.severity === 'CRITICAL' ? 'danger' : 'warning'} testID={`live-alert-${a.type}`}>{`${a.message} (${formatDateTime(a.raised_at)})`}</Notice>
                  ))}
              </View>
            </Card>
            <MatchesCard />
            <Card testID="pipeline-card" style={{ flexGrow: 1, flexBasis: 320, maxWidth: '100%', gap: spacing.sm, padding: spacing.lg }}>
              <Text variant="heading">Pipeline de données</Text>
              {!canInsights ? <Text variant="caption" muted>Réservé aux rôles administrateur, catalogue, analyste et logistique.</Text> : pipeline.isLoading ? <LoadingList rows={1} />
                : pipeline.isError ? <Unavailable testID="pipeline-unavailable" what="État du pipeline" why={`${describeError(pipeline.error)} (profil « data » requis).`} />
                : !pipeline.data?.available ? <Text muted testID="pipeline-never-ran">Le pipeline n'a encore traité aucun lot : aucun chiffre analytique n'est présenté.</Text>
                : (() => {
                  const p = pipeline.data.pipelines.process;
                  return p ? (
                    <View style={{ gap: spacing.xs }}>
                      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
                        <Badge testID="pipeline-freshness" label={p.stale ? `Fraîcheur dégradée : dernier lot il y a ${Math.round(p.age_seconds ?? 0)} s` : `À jour : dernier lot il y a ${Math.round(p.age_seconds ?? 0)} s`} tone={p.stale ? 'warning' : 'success'} />
                      </View>
                      <Text variant="small" testID="pipeline-counters">{`${p.events_valid} événements valides · ${p.events_invalid} en quarantaine · ${p.events_duplicate} doublons écartés · ${p.events_late} arrivés en retard (dont le jeu de démonstration initial)`}</Text>
                    </View>
                  ) : <Text muted>Aucun lot traité.</Text>;
                })()}
            </Card>
          </View>
        </>
      )}
    </>
  );
}

/** Correspondances disponibles (extension A3) : demandes de réparation dont une pièce certifiée a été rapprochée automatiquement ; la décision reste humaine. */
function MatchesCard() {
  const allowed = useAllowed('repairs.read');
  const q = useMatchedRepairs();
  return (
    <Card testID="matches-card" style={{ flexGrow: 1, flexBasis: 320, maxWidth: '100%', gap: spacing.sm, padding: spacing.lg }}>
      <Text variant="heading">Correspondances de pièces</Text>
      {!allowed ? <Text variant="caption" muted>Réservé aux rôles administrateur, commercial, logistique et analyste.</Text>
        : q.isLoading ? <LoadingList rows={1} />
        : q.isError ? <Unavailable testID="matches-unavailable" what="Correspondances" why={`${describeError(q.error)}`} />
        : (q.data?.total ?? 0) === 0 ? <Text muted testID="matches-empty">Aucune demande n'attend de décision.</Text>
        : (
          <View style={{ gap: spacing.xs }}>
            <Badge testID="matches-count" label={`${q.data?.total} demande(s) avec une pièce proposée`} tone="info" />
            {q.data?.items.map((r) => <Text key={r.id} variant="small">{r.equipment_model} · {r.proposals?.length ?? 0} proposition(s)</Text>)}
            <Button testID="matches-open" label="Voir les réparations" variant="secondary" onPress={() => router.navigate('/repairs')} />
          </View>
        )}
      <Text variant="caption" muted>Rapprochement automatique toutes les 30 s ; rien n'est réservé sans décision.</Text>
    </Card>
  );
}

export { PAID_STATUSES };
