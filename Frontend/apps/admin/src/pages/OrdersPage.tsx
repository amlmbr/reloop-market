/** Route « /orders » : liste paginée, filtre et tri serveur, détail, historique, création et transitions de statut selon le rôle (onglet 2). */
import React, { useEffect, useRef, useState } from 'react';
import { useLocalSearchParams } from 'expo-router';
import { ScrollView, View } from 'react-native';
import * as Crypto from 'expo-crypto';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, CollapsibleFilters, EmptyState, ErrorState, LoadingList, Notice, OrderStatusBadge, Text, TextField, formatDateTime, formatMoney, useLang, t } from '@reloop/ui';
import { colors, orderStatus, radii, spacing } from '@reloop/design-tokens';
import type { Customer, Product } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { can } from '../contexte/permissions';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed } from '../services/queries';
import { parseWindow } from '../services/overview';
import { PERIODS, periodBounds, periodLabel, type Period } from '../services/assistantActions';

const STATUSES = ['PENDING', 'PAYMENT_PENDING', 'PAID', 'PREPARING', 'SHIPPED', 'DELIVERED', 'PAYMENT_FAILED', 'CANCELLED'];
const NEXT: Record<string, { to: 'PREPARING' | 'SHIPPED' | 'DELIVERED'; label: string }> = {
  PAID: { to: 'PREPARING', label: 'Passer en préparation' }, PREPARING: { to: 'SHIPPED', label: 'Expédier (consomme le stock)' }, SHIPPED: { to: 'DELIVERED', label: 'Marquer livrée' },
};

function Detail({ id, onClose }: { id: number; onClose: () => void }) {
  const api = useApi();
  const { user } = useAuth();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['order', id], queryFn: () => api.order(id), refetchInterval: 5000 });
  const transition = useMutation({
    mutationFn: (to: 'PREPARING' | 'SHIPPED' | 'DELIVERED') => api.transitionOrder(id, to),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['order', id] }); void qc.invalidateQueries({ queryKey: ['orders'] }); void qc.invalidateQueries({ queryKey: ['stock-all'] }); },
  });
  if (q.isLoading) return <LoadingList rows={1} />;
  if (q.isError) return <ErrorState testID="order-detail-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  const o = q.data!;
  const next = NEXT[o.status];
  return (
    <Card testID="order-detail" style={{ gap: spacing.md, flexGrow: 1, flexBasis: 360, maxWidth: '100%' }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
        <Text variant="heading" testID="order-detail-title">Commande n° {o.id}</Text>
        <OrderStatusBadge status={o.status} />
      </View>
      <Text muted>Client commercial n° {o.customer_id} · créée le {formatDateTime(o.created_at)}</Text>
      <Text variant="title" style={{ color: colors.accentStrong }}>{formatMoney(o.total_cents, o.currency)}</Text>
      <View style={{ gap: spacing.xs }}>
        <Text variant="heading">Lignes</Text>
        {o.items?.map((i) => <View key={i.product_id} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}><Text style={{ flexShrink: 1 }}>{i.quantity} × {i.name} <Text variant="caption" muted>({i.sku})</Text></Text><Text>{formatMoney(i.line_total_cents)}</Text></View>)}
      </View>
      {o.saga ? (
        <View style={{ gap: spacing.xs }} testID="order-saga">
          <Text variant="heading">Saga</Text>
          <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
            <Badge label={`État : ${o.saga.state}`} tone={o.saga.state === 'COMPLETED' ? 'success' : o.saga.state?.startsWith('COMPENS') || o.saga.state === 'FAILED' ? 'danger' : 'warning'} />
            {o.saga.next_action ? <Badge label={`Prochaine action : ${o.saga.next_action}`} tone="warning" /> : null}
          </View>
          {o.saga.last_error ? <Text variant="small" muted>Dernière erreur : {o.saga.last_error}</Text> : null}
          <Text variant="caption" muted>Réservation : {o.saga.reservation_id ?? '—'} · Paiement : {o.saga.payment_id ?? '—'}</Text>
        </View>
      ) : null}
      <View style={{ gap: spacing.xs }} testID="order-history">
        <Text variant="heading">Historique</Text>
        {o.history?.map((h, i) => <View key={i} style={{ flexDirection: 'row', justifyContent: 'space-between' }}><Text>{orderStatus[h.to_status ?? '']?.label ?? h.to_status}</Text><Text variant="small" muted>{h.changed_at ? formatDateTime(h.changed_at) : ''}</Text></View>)}
      </View>
      {next && can(user?.roles, 'orders.transition') ? (
        <View style={{ gap: spacing.sm }}>
          <Button testID="transition-button" label={next.label} loading={transition.isPending} onPress={() => transition.mutate(next.to)} />
          {transition.isError ? <Notice tone="danger" testID="transition-error">{describeError(transition.error)}</Notice> : null}
        </View>
      ) : null}
      <Button testID="order-detail-close" label="Fermer" variant="ghost" onPress={onClose} />
    </Card>
  );
}

function CreateOrder({ onCreated, onCancel }: { onCreated: (id: number) => void; onCancel: () => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const key = useRef(`admin-${Crypto.randomUUID()}`);
  const [custQ, setCustQ] = useState('');
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [prodQ, setProdQ] = useState('');
  const [lines, setLines] = useState<{ p: Product; qty: number }[]>([]);
  const customers = useQuery({ queryKey: ['customers-pick', custQ], enabled: custQ.length >= 2 && !customer, queryFn: () => api.customers({ q: custQ, pageSize: 5 }) });
  const products = useQuery({ queryKey: ['products-pick', prodQ], enabled: prodQ.length >= 2, queryFn: () => api.products({ filter: { search: prodQ }, pageSize: 5 }) });
  const submit = useMutation({
    mutationFn: () => api.createOrder(lines.map((l) => ({ product_id: l.p.productId, quantity: l.qty })), key.current, customer!.id),
    onSuccess: (o) => { key.current = `admin-${Crypto.randomUUID()}`; void qc.invalidateQueries({ queryKey: ['orders'] }); onCreated(o.id); },
  });
  return (
    <Card testID="create-order" style={{ gap: spacing.md }}>
      <Text variant="heading">Nouvelle commande</Text>
      <Text variant="caption" muted>Le prix et le total sont calculés par le serveur ; la même demande rejouée ne crée jamais de doublon (clé d'idempotence stable).</Text>
      {customer ? (
        <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center', flexWrap: 'wrap' }}>
          <Badge label={`Client : ${customer.company_name}`} tone="info" />
          <Button label="Changer" variant="ghost" onPress={() => setCustomer(null)} />
        </View>
      ) : (
        <View style={{ gap: spacing.sm }}>
          <TextField label="Client commercial (2 lettres minimum)" value={custQ} onChangeText={setCustQ} testID="customer-search" />
          {customers.data?.items.map((c) => <Button key={c.id} testID={`pick-customer-${c.id}`} label={`${c.company_name} (${c.email})`} variant="secondary" onPress={() => setCustomer(c)} />)}
        </View>
      )}
      <View style={{ gap: spacing.sm }}>
        <TextField label="Ajouter une référence (2 lettres minimum)" value={prodQ} onChangeText={setProdQ} testID="product-search" />
        {products.data?.items.map((p) => <Button key={p.productId} testID={`pick-product-${p.productId}`} label={`${p.name} · ${formatMoney(p.priceCents)}`} variant="secondary"
          onPress={() => setLines((cur) => cur.some((l) => l.p.productId === p.productId) ? cur : [...cur, { p, qty: 1 }])} />)}
      </View>
      {lines.map((l) => (
        <View key={l.p.productId} style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
          <Text style={{ flexShrink: 1 }}>{l.p.name}</Text>
          <Button label="−" accessibilityLabel={`Diminuer ${l.p.name}`} variant="secondary" onPress={() => setLines((c) => c.map((x) => x.p.productId === l.p.productId ? { ...x, qty: Math.max(1, x.qty - 1) } : x))} />
          <Text testID={`line-qty-${l.p.productId}`}>{l.qty}</Text>
          <Button label="+" accessibilityLabel={`Augmenter ${l.p.name}`} variant="secondary" onPress={() => setLines((c) => c.map((x) => x.p.productId === l.p.productId ? { ...x, qty: x.qty + 1 } : x))} />
          <Button label="Retirer" variant="ghost" onPress={() => setLines((c) => c.filter((x) => x.p.productId !== l.p.productId))} />
        </View>
      ))}
      {submit.isError ? <Notice tone="danger" testID="create-error">{describeError(submit.error)}</Notice> : null}
      <View style={{ flexDirection: 'row', gap: spacing.md }}>
        <Button testID="create-submit" label="Créer la commande" loading={submit.isPending} disabled={!customer || lines.length === 0} onPress={() => submit.mutate()} />
        <Button label="Annuler" variant="ghost" onPress={onCancel} />
      </View>
    </Card>
  );
}

export default function OrdersPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const api = useApi();
  const { user } = useAuth();
  const allowed = useAllowed('orders.read');
  // Liens profonds (assistant ou favori) : ?status=PAYMENT_FAILED&period=today — valeurs revalidées, jamais appliquées telles quelles.
  const params = useLocalSearchParams<{ status?: string; period?: string; from?: string; to?: string }>();
  const [status, setStatus] = useState<string | undefined>(STATUSES.includes(params.status as never) ? params.status : undefined);
  const [period, setPeriod] = useState<Period | undefined>(PERIODS.includes(params.period as never) ? (params.period as Period) : undefined);
  useEffect(() => {
    if (params.status !== undefined) { setStatus(STATUSES.includes(params.status as never) ? params.status : undefined); setPage(1); }
    if (params.period !== undefined) { setPeriod(PERIODS.includes(params.period as never) ? (params.period as Period) : undefined); setPage(1); }
  }, [params.status, params.period]);
  // Fenêtre EXACTE transmise par le tableau de bord (?from=…&to=… : instants ISO UTC, demi-ouverte [from, to[ comme l'API). Prioritaire sur `period` ; revalidée (format, ordre, 62 jours au plus).
  const [win, setWin] = useState<{ from: string; to: string } | undefined>(parseWindow(params.from, params.to));
  useEffect(() => { if (params.from !== undefined || params.to !== undefined) { const w = parseWindow(params.from, params.to); setWin(w); if (w) setPeriod(undefined); setPage(1); } }, [params.from, params.to]);
  const bounds = win ?? (period ? periodBounds(period) : undefined);
  const [sort, setSort] = useState('created_desc');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const q = useQuery({ queryKey: ['orders', status, period, win?.from, win?.to, sort, page], enabled: allowed, placeholderData: (p) => p, queryFn: () => api.orders({ status, sort, page, pageSize: 10, from: bounds?.from, to: bounds?.to }) });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  if (!allowed) return <View style={{ padding: spacing.lg }}><PageHeader title="Commandes" /><NoRight what="Les commandes sont réservées aux rôles administrateur, analyste, logistique et commercial." /></View>;

  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1200, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Commandes" subtitle="Liste paginée ; filtres et tri appliqués par l'API."
        right={can(user?.roles, 'orders.create') ? <Button testID="new-order" label="Nouvelle commande" onPress={() => setCreating(true)} /> : undefined} />
      {creating ? <CreateOrder onCancel={() => setCreating(false)} onCreated={(id) => { setCreating(false); setSelected(id); }} /> : null}

      <CollapsibleFilters activeCount={(status ? 1 : 0) + (period || win ? 1 : 0) + (sort !== 'created_desc' ? 1 : 0)}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par statut')}>
        <Button testID="status-all" label="Tous" selected={!status} variant={status ? 'secondary' : 'primary'} onPress={() => { setStatus(undefined); setPage(1); }} />
        {STATUSES.map((s) => <Button key={s} testID={`status-${s}`} label={orderStatus[s]?.label ?? s} selected={status === s} variant={status === s ? 'primary' : 'secondary'} onPress={() => { setStatus(s); setPage(1); }} />)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, alignItems: 'center' }} accessibilityRole="toolbar" accessibilityLabel={t('Filtrer par période (jours civils Europe/Paris)')}>
        <Text variant="small" muted>Période :</Text>
        <Button testID="period-all" label="Toutes" selected={!period && !win} variant={period ? 'ghost' : 'primary'} onPress={() => { setPeriod(undefined); setWin(undefined); setPage(1); }} />
        {PERIODS.map((p) => <Button key={p} testID={`period-${p}`} label={periodLabel(p)} selected={period === p} variant={period === p ? 'primary' : 'ghost'} onPress={() => { setPeriod(p); setWin(undefined); setPage(1); }} />)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, alignItems: 'center' }} accessibilityRole="toolbar" accessibilityLabel={t('Trier')}>
        <Text variant="small" muted>Trier :</Text>
        {[['created_desc', 'Plus récentes'], ['created_asc', 'Plus anciennes'], ['total_desc', 'Montant décroissant'], ['total_asc', 'Montant croissant']].map(([k, l]) => <Button key={k} testID={`sort-${k}`} label={l} variant={sort === k ? 'primary' : 'ghost'} onPress={() => { setSort(k); setPage(1); }} />)}
      </View>
      </CollapsibleFilters>
      {win ? (
        <View testID="orders-window" style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, flexWrap: 'wrap', backgroundColor: colors.accentSoft, borderRadius: radii.md, padding: spacing.md }}>
          <Text variant="small" style={{ flexShrink: 1 }}>Fenêtre du tableau de bord : {formatDateTime(win.from)} → {formatDateTime(win.to)} (Europe/Paris), bornes [début, fin[ : une commande créée exactement à la fin n'en fait pas partie.</Text>
          <Button testID="orders-window-clear" label="Effacer la fenêtre" variant="secondary" onPress={() => { setWin(undefined); setPage(1); }} style={{ minHeight: 36 }} />
        </View>
      ) : null}

      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg, alignItems: 'flex-start' }}>
        <View style={{ flexGrow: 2, flexBasis: 420, maxWidth: '100%', gap: spacing.sm }}>
          {q.isLoading ? <LoadingList testID="orders-loading" /> : q.isError ? <ErrorState testID="orders-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
            : q.data?.items.length === 0 ? <EmptyState testID="orders-empty" title="Aucune commande" hint="Aucune commande ne correspond au filtre." /> : (
            <>
              <Text variant="small" muted testID="orders-count">{`${q.data?.total} commande${(q.data?.total ?? 0) > 1 ? 's' : ''} · page ${page} sur ${pages}`}</Text>
              {q.data?.items.map((o) => (
                <Card key={o.id} testID={`row-${o.id}`} accessibilityLabel={t(`Commande ${o.id}`)} onPress={() => setSelected(o.id)} style={{ gap: spacing.xs, borderColor: selected === o.id ? colors.accent : colors.border }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                    <Text variant="heading">n° {o.id}</Text><OrderStatusBadge status={o.status} />
                  </View>
                  <Text variant="small" muted>Client n° {o.customer_id} · {formatDateTime(o.created_at)}</Text>
                  <Text variant="heading">{formatMoney(o.total_cents, o.currency)}</Text>
                </Card>
              ))}
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                <Button testID="page-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((p) => p - 1)} />
                <Text variant="small" muted>Page {page} / {pages}</Text>
                <Button testID="page-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((p) => p + 1)} />
              </View>
            </>
          )}
        </View>
        {selected !== null ? <Detail id={selected} onClose={() => setSelected(null)} /> : null}
      </View>
    </ScrollView>
  );
}
