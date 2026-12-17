/** Route « /logistics » : entrepôts et taux de remplissage, stocks, réception, mouvements, exemplaires (onglet 4). */
import React, { useEffect, useRef, useState } from 'react';
import { useLocalSearchParams } from 'expo-router';
import { ScrollView, View } from 'react-native';
import * as Crypto from 'expo-crypto';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, Text, TextField, formatDateTime, useLang, t } from '@reloop/ui';
import { colors, radii, spacing, status, decimal } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed, useWarehouses } from '../services/queries';
import { Units } from '../components/Units';

type Section = 'warehouses' | 'stock' | 'movements' | 'reservations' | 'units';
const pct = (n: number) => `${decimal(n.toString())} %`;
const MOVEMENT_LABELS: Record<string, string> = { RECEIPT: 'Réception', RESERVATION: 'Réservation', RELEASE: 'Libération', SHIPMENT: 'Expédition', ADJUSTMENT: 'Ajustement' };

function FillBar({ value }: { value: number }) {
  const alert = value > 90;
  return (
    <View accessible accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: Math.min(100, Math.round(value)) }} accessibilityLabel={t(`Remplissage ${pct(value)}`)}
      style={{ height: 10, borderRadius: radii.sm, backgroundColor: colors.border, overflow: 'hidden' }}>
      <View style={{ width: `${Math.min(100, value)}%`, height: 10, backgroundColor: alert ? status.danger.fg : colors.accent }} />
    </View>
  );
}

function ReceiveForm({ onClose }: { onClose: () => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const warehouses = useWarehouses();
  const key = useRef(`recv-${Crypto.randomUUID()}`);
  const [productId, setProductId] = useState('');
  const [warehouseId, setWarehouseId] = useState<number | null>(null);
  const [quantity, setQuantity] = useState('');
  const [reference, setReference] = useState('');
  const [localError, setLocalError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => {
      const pid = Number(productId); const qty = Number(quantity);
      if (!Number.isInteger(pid) || pid <= 0) throw new Error('LOCAL:Numéro de référence : entier positif attendu');
      if (warehouseId === null) throw new Error('LOCAL:Choisissez un entrepôt');
      if (!Number.isInteger(qty) || qty <= 0) throw new Error('LOCAL:Quantité : entier strictement positif attendu');
      setLocalError(null);
      return api.receiveStock({ product_id: pid, warehouse_id: warehouseId, quantity: qty, reference: reference.trim() || undefined }, key.current);
    },
    onSuccess: () => {
      setDone(`Réception enregistrée : +${quantity} unité(s) de la référence ${productId}.`);
      key.current = `recv-${Crypto.randomUUID()}`; // nouvelle réception = nouvelle clé ; un rejeu de la MÊME demande réutilise la clé
      setQuantity(''); setReference('');
      void qc.invalidateQueries({ queryKey: ['stock-all'] }); void qc.invalidateQueries({ queryKey: ['stock-page'] });
      void qc.invalidateQueries({ queryKey: ['warehouses'] }); void qc.invalidateQueries({ queryKey: ['movements'] });
    },
    onError: (e) => { if (e instanceof Error && e.message.startsWith('LOCAL:')) setLocalError(e.message.slice(6)); },
  });
  const serverError = m.isError && !(m.error instanceof Error && m.error.message.startsWith('LOCAL:')) ? m.error : null;
  return (
    <Card testID="receive-form" style={{ gap: spacing.md }}>
      <Text variant="heading">Réceptionner du stock</Text>
      <Text variant="caption" muted>Ajoute des unités physiques dans un entrepôt. Une réception refusée pour capacité dépassée n'est jamais enregistrée à moitié.</Text>
      <TextField label="Numéro de référence produit" value={productId} onChangeText={setProductId} testID="recv-product" keyboardType="number-pad" />
      <View style={{ gap: spacing.xs }}>
        <Text variant="small" muted>Entrepôt</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
          {warehouses.data?.map((w) => <Button key={w.id} testID={`recv-wh-${w.code}`} label={`${w.name} (${pct(w.fill_rate_pct)})`} variant={warehouseId === w.id ? 'primary' : 'secondary'} onPress={() => setWarehouseId(w.id)} />)}
        </View>
      </View>
      <TextField label="Quantité" value={quantity} onChangeText={setQuantity} testID="recv-quantity" keyboardType="number-pad" />
      <TextField label="Référence du bon de livraison (facultatif)" value={reference} onChangeText={setReference} testID="recv-reference" />
      {localError ? <Notice tone="danger" testID="recv-local-error">{localError}</Notice> : null}
      {serverError ? <Notice tone="danger" testID="recv-error">{describeError(serverError)}</Notice> : null}
      {done ? <Notice tone="success" testID="recv-done">{done}</Notice> : null}
      <View style={{ flexDirection: 'row', gap: spacing.md }}>
        <Button testID="recv-submit" label="Enregistrer la réception" loading={m.isPending} onPress={() => { setDone(null); m.mutate(); }} />
        <Button label="Fermer" variant="ghost" onPress={onClose} />
      </View>
    </Card>
  );
}

function Warehouses() {
  const q = useWarehouses();
  if (q.isLoading) return <LoadingList rows={3} testID="wh-loading" />;
  if (q.isError) return <ErrorState testID="wh-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  if (!q.data?.length) return <EmptyState title="Aucun entrepôt" />;
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
      {q.data.map((w) => (
        <Card key={w.id} testID={`wh-${w.code}`} style={{ flexGrow: 1, flexBasis: 300, maxWidth: '100%', gap: spacing.sm }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
            <Text variant="heading">{w.name}</Text>
            {w.status === 'SATURATION_PROCHE' ? <Badge testID={`wh-alert-${w.code}`} label="Saturation proche" tone="danger" /> : <Badge label="Normal" tone="success" />}
          </View>
          <FillBar value={w.fill_rate_pct} />
          <Text testID={`wh-rate-${w.code}`}>{pct(w.fill_rate_pct)} rempli</Text>
          <Text variant="small" muted>{w.used_units} / {w.capacity_units} unités (dont {w.reserved_units} réservées) · code {w.code}</Text>
        </Card>
      ))}
    </View>
  );
}

function Stock({ initialLow = false }: { initialLow?: boolean }) {
  const api = useApi();
  const [lowOnly, setLowOnly] = useState(initialLow);
  useEffect(() => { setLowOnly(initialLow); setPage(1); }, [initialLow]);   // lien profond « ?low=1 » depuis la vue d'ensemble
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ['stock-page', lowOnly, page], placeholderData: (p) => p, refetchInterval: 15_000, queryFn: () => api.stock({ lowOnly: lowOnly || undefined, page, pageSize: 15 }) });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  return (
    <View style={{ gap: spacing.sm }}>
      <View style={{ flexDirection: 'row', gap: spacing.sm }}>
        <Button testID="stock-all" label="Tout le stock" variant={lowOnly ? 'secondary' : 'primary'} onPress={() => { setLowOnly(false); setPage(1); }} />
        <Button testID="stock-low" label="Sous le seuil seulement" variant={lowOnly ? 'primary' : 'secondary'} onPress={() => { setLowOnly(true); setPage(1); }} />
      </View>
      {q.isLoading ? <LoadingList testID="stock-loading" /> : q.isError ? <ErrorState testID="stock-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
        : q.data?.items.length === 0 ? <EmptyState testID="stock-empty" title="Aucune ligne de stock" hint={lowOnly ? 'Aucune référence sous son seuil de réapprovisionnement.' : undefined} /> : (
        <>
          <Text variant="small" muted testID="stock-count">{q.data?.total} ligne(s) · page {page} sur {pages} · disponible = physique − réservé</Text>
          {q.data?.items.map((l) => (
            <Card key={`${l.product_id}-${l.warehouse_id}`} testID={`stock-${l.product_id}-${l.warehouse_id}`} style={{ gap: spacing.xs }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                <Text variant="heading">Réf. {l.product_id} · entrepôt {l.warehouse_id}</Text>
                {l.is_low ? <Badge label="Sous le seuil" tone={l.quantity_available === 0 ? 'danger' : 'warning'} /> : null}
              </View>
              <Text variant="small" muted>Physique {l.quantity_on_hand} · réservé {l.quantity_reserved} · <Text variant="small">disponible {l.quantity_available}</Text> · seuil {l.reorder_threshold}</Text>
            </Card>
          ))}
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
            <Button testID="spage-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((n) => n - 1)} />
            <Text variant="small" muted>Page {page} / {pages}</Text>
            <Button testID="spage-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((n) => n + 1)} />
          </View>
        </>
      )}
    </View>
  );
}

function Movements() {
  const api = useApi();
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ['movements', page], placeholderData: (p) => p, refetchInterval: 15_000, queryFn: () => api.movements({ page, pageSize: 15 }) });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  if (q.isLoading) return <LoadingList testID="mv-loading" />;
  if (q.isError) return <ErrorState testID="mv-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  if (!q.data?.items.length) return <EmptyState testID="mv-empty" title="Aucun mouvement" />;
  return (
    <View style={{ gap: spacing.sm }}>
      <Text variant="small" muted testID="mv-count">{q.data.total} mouvement(s) · plus récents d'abord · page {page} sur {pages}</Text>
      {q.data.items.map((m) => (
        <Card key={m.id} testID={`mv-${m.id}`} style={{ gap: spacing.xs }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
            <Text variant="heading">{MOVEMENT_LABELS[m.movement_type] ?? m.movement_type}</Text>
            <Text variant="small" muted>{formatDateTime(m.occurred_at)}</Text>
          </View>
          <Text variant="small" muted>Réf. {m.product_id} · entrepôt {m.warehouse_id} · physique {m.quantity_delta > 0 ? '+' : ''}{m.quantity_delta} · réservé {m.reserved_delta > 0 ? '+' : ''}{m.reserved_delta}{m.reference ? ` · ${m.reference}` : ''}</Text>
        </Card>
      ))}
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        <Button testID="mvpage-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((n) => n - 1)} />
        <Text variant="small" muted>Page {page} / {pages}</Text>
        <Button testID="mvpage-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((n) => n + 1)} />
      </View>
    </View>
  );
}

const RES_STATUS: Record<string, { label: string; tone: 'success' | 'warning' | 'danger' | 'neutral' | 'info' }> = {
  RESERVED: { label: 'Réservé', tone: 'warning' }, CONFIRMED: { label: 'Confirmé', tone: 'success' }, RELEASED: { label: 'Libéré', tone: 'neutral' }, EXPIRED: { label: 'Expiré', tone: 'danger' },
};

function Reservations() {
  const api = useApi();
  const [status, setStatus] = useState<string | undefined>();
  const q = useQuery({ queryKey: ['reservations', status], refetchInterval: 15_000, queryFn: () => api.reservations({ status }) });
  return (
    <View style={{ gap: spacing.sm }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
        <Button testID="res-all" label="Toutes" variant={status ? 'secondary' : 'primary'} onPress={() => setStatus(undefined)} />
        {Object.entries(RES_STATUS).map(([k, v]) => <Button key={k} testID={`res-${k}`} label={v.label} variant={status === k ? 'primary' : 'secondary'} onPress={() => setStatus(k)} />)}
      </View>
      {q.isLoading ? <LoadingList testID="res-loading" /> : q.isError ? <ErrorState testID="res-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
        : !q.data?.length ? <EmptyState testID="res-empty" title="Aucune réservation" hint="Aucune réservation ne correspond au filtre." /> : q.data.slice(0, 50).map((r) => (
        <Card key={r.id} testID={`res-${r.id}`} style={{ gap: spacing.xs }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
            <Text variant="heading">Commande n° {r.order_id}</Text>
            <Badge label={RES_STATUS[r.status]?.label ?? r.status} tone={RES_STATUS[r.status]?.tone ?? 'neutral'} />
          </View>
          <Text variant="small" muted>{r.items.map((i) => `${i.quantity} × réf. ${i.product_id} (entrepôt ${i.warehouse_id})`).join(' · ')}{r.expires_at ? ` · expire ${formatDateTime(r.expires_at)}` : ''}</Text>
        </Card>
      ))}
      {q.data && q.data.length > 50 ? <Text variant="caption" muted>50 premières réservations affichées sur {q.data.length}.</Text> : null}
    </View>
  );
}

export default function LogisticsPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const canWh = useAllowed('warehouses.read');
  const canStock = useAllowed('stock.read');
  const canMv = useAllowed('movements.read');
  const canRes = useAllowed('reservations.read');
  const canReceive = useAllowed('stock.receive');
  const canUnits = useAllowed('units.read');
  const sections: { id: Section; label: string; ok: boolean }[] = [
    { id: 'warehouses', label: 'Entrepôts', ok: canWh }, { id: 'stock', label: 'Stock', ok: canStock },
    { id: 'movements', label: 'Mouvements', ok: canMv }, { id: 'reservations', label: 'Réservations', ok: canRes }, { id: 'units', label: 'Exemplaires', ok: canUnits },
  ];
  const visible = sections.filter((s) => s.ok);
  // Liens profonds (vue d'ensemble, assistant) : ?section=stock&low=1 — revalidés contre la liste fermée des sections.
  const params = useLocalSearchParams<{ section?: string; low?: string }>();
  const fromLink = (['warehouses', 'stock', 'movements', 'reservations', 'units'] as const).find((s) => s === params.section) ?? null;
  const [chosen, setChosen] = useState<Section | null>(fromLink);
  useEffect(() => { if (fromLink) setChosen(fromLink); }, [fromLink]);
  const [receiving, setReceiving] = useState(false);
  const section = visible.find((s) => s.id === chosen)?.id ?? visible[0]?.id;
  if (!section) return <View style={{ padding: spacing.lg }}><PageHeader title="Logistique" /><NoRight what="La logistique est réservée aux rôles administrateur, analyste, logistique et catalogue (stock)." /></View>;

  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1200, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Logistique" subtitle="Entrepôts, stock, mouvements et réservations lus en direct (rafraîchis toutes les 15 s)."
        right={canReceive ? <Button testID="receive-open" label="Réceptionner du stock" onPress={() => setReceiving(true)} /> : undefined} />
      {receiving && canReceive ? <ReceiveForm onClose={() => setReceiving(false)} /> : null}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="tablist">
        {visible.map((s) => <Button key={s.id} testID={`lsec-${s.id}`} label={s.label} variant={section === s.id ? 'primary' : 'secondary'} onPress={() => setChosen(s.id)} />)}
      </View>
      {section === 'warehouses' ? <Warehouses /> : section === 'stock' ? <Stock initialLow={params.low === '1'} /> : section === 'movements' ? <Movements /> : section === 'units' ? <Units /> : <Reservations />}
    </ScrollView>
  );
}
