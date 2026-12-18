/**
 * Route « /deliveries » : rubrique Livraisons de la logistique (ADR-031). Compteurs réels par état, recherche et filtres exécutés par l'API, liste, détail avec historique complet,
 * sélection du livreur, affectation / réaffectation / retrait avec motif, proposition d'affectation EXPLIQUÉE (règles simples : zone, disponibilité, capacité, charge ; aucun trajet
 * optimal), incidents, retours et accès à la commande. React Native pur : même code sur web, tablette et téléphone.
 * Le serveur contrôle toutes les transitions et les droits ; l'écran ne propose que les actions possibles et affiche tel quel un refus du serveur.
 */
import React, { useState } from 'react';
import { ScrollView, View } from 'react-native';
import { router } from 'expo-router';
import * as Crypto from 'expo-crypto';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, CollapsibleFilters, EmptyState, ErrorState, LoadingList, Notice, Text, TextField, formatDateTime, useLang, t } from '@reloop/ui';
import { colors, radii, spacing } from '@reloop/design-tokens';
import type { Courier, DeliveryDetail, DeliveryStatus } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { can } from '../contexte/permissions';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed } from '../services/queries';
import { LiveDeliveries } from '../components/LiveDeliveries';
import { DELIVERY_LABEL, DELIVERY_STATES, DELIVERY_TONE, EVENT_LABEL, INCIDENT_LABEL, ROLE_LABEL, logisticsActions } from '../services/delivery';

type Action = 'ready' | 'assign' | 'reassign' | 'unassign' | 'return' | 'return/receive';

function Detail({ id, couriers, onClose }: { id: number; couriers: Courier[]; onClose: () => void }) {
  const api = useApi();
  const { user } = useAuth();
  const qc = useQueryClient();
  const write = can(user?.roles, 'deliveries.write');
  const [reason, setReason] = useState('');
  const [courierId, setCourierId] = useState<number | null>(null);
  const [showSuggestion, setShowSuggestion] = useState(false);
  const q = useQuery({ queryKey: ['delivery', id], queryFn: () => api.delivery(id), refetchInterval: 5000 });
  const suggestion = useQuery({ queryKey: ['delivery-suggestion', id, q.data?.delivery.status], enabled: showSuggestion && q.data?.delivery.status === 'READY', queryFn: () => api.deliverySuggestion(id) });
  const act = useMutation({
    mutationFn: (v: { action: Action; body?: Record<string, unknown> }) => api.deliveryAction(id, v.action, v.body, `ui-${Crypto.randomUUID()}`),
    onSuccess: (d: DeliveryDetail) => {
      qc.setQueryData(['delivery', id], d);
      setReason(''); setCourierId(null); setShowSuggestion(false);
      void qc.invalidateQueries({ queryKey: ['deliveries'] }); void qc.invalidateQueries({ queryKey: ['couriers'] });
    },
  });
  if (q.isLoading) return <LoadingList rows={1} />;
  if (q.isError) return <ErrorState testID="delivery-detail-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  const d = q.data!;
  const del = d.delivery;
  const a = logisticsActions(del);
  const needReason = !!courierId;
  return (
    <Card testID="delivery-detail" style={{ gap: spacing.md, flexGrow: 1, flexBasis: 380, maxWidth: '100%' }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap', alignItems: 'center' }}>
        <Text variant="heading" testID="delivery-detail-title">{del.ticket_number}</Text>
        <Badge testID="delivery-detail-status" label={DELIVERY_LABEL[del.status]} tone={DELIVERY_TONE[del.status]} />
      </View>
      <Text muted>Commande n° {del.order_id} ({del.order_status}) · {del.customer_name}</Text>
      <Text testID="delivery-address">{d.address_line ?? 'Adresse non renseignée'}</Text>
      <Text variant="small" muted>Zone {del.zone ?? 'inconnue'} · {del.total_quantity} pièce{del.total_quantity > 1 ? 's' : ''} · {del.attempts}/3 tentative{del.attempts > 1 ? 's' : ''} échouée{del.attempts > 1 ? 's' : ''}</Text>
      <Text testID="delivery-courier">{del.courier_name ? `Livreur : ${del.courier_name}` : 'Aucun livreur affecté'}</Text>
      <Button testID="delivery-open-order" label="Ouvrir la commande" variant="secondary" onPress={() => router.navigate({ pathname: '/orders', params: { status: del.order_status } } as never)} />

      <View style={{ gap: spacing.xs }} testID="delivery-lines">
        <Text variant="heading">Colis</Text>
        {d.lines.map((l) => (
          <View key={l.order_item_id} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
            <Text style={{ flexShrink: 1 }}>{l.product_name} <Text variant="caption" muted>({l.product_sku})</Text></Text>
            <Text>{l.delivered_quantity} / {l.quantity}</Text>
          </View>
        ))}
      </View>
      {d.delivered_to || d.proof_note ? <Notice tone="success" testID="delivery-proof">Confirmation de livraison : reçue par {d.delivered_to ?? 'non précisé'}{d.proof_note ? ` — ${d.proof_note}` : ''}.</Notice> : null}
      {d.return_qc ? <Notice tone={d.return_qc === 'OK' ? 'info' : 'warning'} testID="delivery-return-qc">Retour contrôlé : {d.return_qc === 'OK' ? 'conforme' : 'abîmé'}{d.return_note ? ` — ${d.return_note}` : ''}. Aucune remise en stock automatique : elle passe par la réception de stock.</Notice> : null}

      {write ? (
        <View style={{ gap: spacing.sm }} testID="delivery-actions">
          {a.ready ? <Button testID="delivery-ready" label="Marquer prête à partir" loading={act.isPending} onPress={() => act.mutate({ action: 'ready' })} /> : null}
          {del.status === 'TICKET_ISSUED' && !a.ready ? <Text variant="small" muted>La commande doit d'abord être mise en préparation (page Commandes).</Text> : null}
          {a.assign || a.reassign ? (
            <View style={{ gap: spacing.sm }}>
              <Text variant="heading">{a.assign ? 'Affecter un livreur' : 'Réaffecter'}</Text>
              {a.assign ? <Button testID="delivery-suggest" label="Proposer un livreur (expliqué)" variant="secondary" onPress={() => setShowSuggestion(true)} /> : null}
              {suggestion.isLoading ? <Text muted>Calcul de la proposition…</Text> : null}
              {suggestion.data ? (
                <View testID="delivery-suggestion" style={{ gap: spacing.xs, backgroundColor: colors.accentSoft, borderRadius: radii.md, padding: spacing.md }}>
                  <Text style={{ fontWeight: '700' }}>{suggestion.data.best ? `Proposition : ${suggestion.data.best.name}` : 'Aucun livreur éligible'}</Text>
                  {suggestion.data.best?.reasons.map((r) => <Text key={r} variant="small">• {r}</Text>)}
                  {suggestion.data.excluded.map((e) => <Text key={e} variant="caption" muted>Écarté : {e}</Text>)}
                  <Text variant="caption" muted>{suggestion.data.note}</Text>
                  {suggestion.data.best ? <Button testID="delivery-suggest-pick" label={`Choisir ${suggestion.data.best.name}`} variant="secondary" onPress={() => setCourierId(suggestion.data!.best!.courier_id)} /> : null}
                </View>
              ) : null}
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="radiogroup" accessibilityLabel={t('Livreur')}>
                {couriers.map((c) => (
                  <Button key={c.id} testID={`courier-${c.id}`} selected={courierId === c.id} variant={courierId === c.id ? 'primary' : 'secondary'} disabled={!c.active || c.id === del.courier_id}
                    label={`${c.display_name} · ${c.load}/${c.capacity}${c.available ? '' : ' · indisponible'}`} onPress={() => setCourierId(c.id)} />
                ))}
              </View>
              {needReason || a.reassign ? <TextField testID="delivery-reason" label={a.reassign ? 'Motif (obligatoire)' : 'Motif (obligatoire hors zone ou hors disponibilité déclarée)'} value={reason} onChangeText={setReason} /> : null}
              <Button testID="delivery-assign" label={a.assign ? 'Affecter' : 'Réaffecter'} disabled={!courierId || (a.reassign && !reason.trim())} loading={act.isPending}
                onPress={() => act.mutate({ action: a.assign ? 'assign' : 'reassign', body: { courier_id: courierId, reason: reason.trim() || undefined } })} />
            </View>
          ) : null}
          {a.unassign ? (
            <View style={{ gap: spacing.xs }}>
              <TextField testID="delivery-unassign-reason" label="Motif du retrait de l'affectation" value={reason} onChangeText={setReason} />
              <Button testID="delivery-unassign" label="Retirer l'affectation" variant="secondary" disabled={!reason.trim()} onPress={() => act.mutate({ action: 'unassign', body: { reason: reason.trim() } })} />
            </View>
          ) : null}
          {a.startReturn ? (
            <View style={{ gap: spacing.xs }}>
              <TextField testID="delivery-return-reason" label="Motif du retour" value={reason} onChangeText={setReason} />
              <Button testID="delivery-return" label="Lancer le retour du colis" variant="secondary" disabled={!reason.trim()} onPress={() => act.mutate({ action: 'return', body: { reason: reason.trim() } })} />
            </View>
          ) : null}
          {a.receiveReturn ? (
            <View style={{ gap: spacing.xs }}>
              <Text variant="heading">Réceptionner le colis retourné</Text>
              <TextField testID="delivery-receive-note" label="Note de contrôle (facultatif)" value={reason} onChangeText={setReason} />
              <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
                <Button testID="delivery-receive-ok" label="Conforme" onPress={() => act.mutate({ action: 'return/receive', body: { qc: 'OK', note: reason.trim() || undefined } })} />
                <Button testID="delivery-receive-damaged" label="Abîmé" variant="secondary" onPress={() => act.mutate({ action: 'return/receive', body: { qc: 'DAMAGED', note: reason.trim() || undefined } })} />
              </View>
            </View>
          ) : null}
          {act.isError ? <Notice tone="danger" testID="delivery-error">{describeError(act.error)}</Notice> : null}
        </View>
      ) : <Text variant="small" muted>Lecture seule : l'affectation est réservée à la logistique et à l'administration.</Text>}

      {d.incidents.length ? (
        <View style={{ gap: spacing.xs }} testID="delivery-incidents">
          <Text variant="heading">Incidents</Text>
          {d.incidents.map((i) => <Text key={i.id} variant="small">{INCIDENT_LABEL[i.kind] ?? i.kind}{i.note ? ` — ${i.note}` : ''} <Text variant="caption" muted>({formatDateTime(i.created_at)})</Text></Text>)}
        </View>
      ) : null}
      <View style={{ gap: spacing.xs }} testID="delivery-history">
        <Text variant="heading">Historique</Text>
        {d.events.length === 0 ? <Text muted>Aucun événement.</Text> : d.events.map((e) => (
          <View key={e.id} style={{ gap: 2 }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
              <Text style={{ flexShrink: 1 }}>{EVENT_LABEL[e.type] ?? e.type}</Text><Text variant="small" muted>{formatDateTime(e.occurred_at)}</Text>
            </View>
            <Text variant="caption" muted>{ROLE_LABEL[e.actor_role] ?? e.actor_role}{e.reason ? ` · ${e.reason}` : ''}</Text>
          </View>
        ))}
      </View>
      <Button testID="delivery-detail-close" label="Fermer" variant="ghost" onPress={onClose} />
    </Card>
  );
}

export default function DeliveriesPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const api = useApi();
  const allowed = useAllowed('deliveries.read');
  const [state, setState] = useState<DeliveryStatus | undefined>();
  const [unassigned, setUnassigned] = useState(false);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number | null>(null);
  const list = useQuery({ queryKey: ['deliveries', state, unassigned, search, page], enabled: allowed, placeholderData: (p) => p, refetchInterval: 10_000,
    queryFn: () => api.deliveries({ state, unassigned, q: search.trim() || undefined, page, pageSize: 10 }) });
  const couriers = useQuery({ queryKey: ['couriers'], enabled: allowed, refetchInterval: 15_000, queryFn: () => api.couriers() });
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;
  if (!allowed) return <View style={{ padding: spacing.lg }}><PageHeader title="Livraisons" /><NoRight what="Les livraisons sont réservées aux rôles administrateur, logistique et analyste." /></View>;
  const counters = list.data?.counters ?? {};
  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1200, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Livraisons" subtitle="Préparation, affectation des livreurs et suivi. Compteurs, recherche et filtres viennent de l'API." />
      <LiveDeliveries counters={counters} courierStats={{ available: (couriers.data ?? []).filter((c) => c.active && c.available).length, total: (couriers.data ?? []).filter((c) => c.active).length,
        load: (couriers.data ?? []).reduce((n, c) => n + (c.load ?? 0), 0), capacity: (couriers.data ?? []).reduce((n, c) => n + (c.capacity ?? 0), 0) }} />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} testID="delivery-counters" accessibilityRole="toolbar" accessibilityLabel={t('Compteurs par état')}>
        <Button testID="state-all" label={`Toutes (${Object.values(counters).reduce((s, n) => s + n, 0)})`} selected={!state} variant={state ? 'secondary' : 'primary'} onPress={() => { setState(undefined); setPage(1); }} />
        {DELIVERY_STATES.map((s) => (
          <Button key={s} testID={`state-${s}`} label={`${t(DELIVERY_LABEL[s])} (${counters[s] ?? 0})`} selected={state === s} variant={state === s ? 'primary' : 'secondary'} onPress={() => { setState(s); setPage(1); }} />
        ))}
      </View>
      <CollapsibleFilters activeCount={(unassigned ? 1 : 0) + (search.trim() ? 1 : 0)}>
        <TextField testID="delivery-search" label="Rechercher (ticket, client, ville, n° de commande)" value={search} onChangeText={(v) => { setSearch(v); setPage(1); }} />
        <View style={{ flexDirection: 'row', gap: spacing.sm }}>
          <Button testID="filter-unassigned" label="À affecter seulement" selected={unassigned} variant={unassigned ? 'primary' : 'secondary'} onPress={() => { setUnassigned((u) => !u); setPage(1); }} />
        </View>
      </CollapsibleFilters>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg, alignItems: 'flex-start' }}>
        <View style={{ flexGrow: 2, flexBasis: 420, maxWidth: '100%', gap: spacing.sm }}>
          {list.isLoading ? <LoadingList testID="deliveries-loading" />
            : list.isError ? <ErrorState testID="deliveries-error" message={describeError(list.error)} correlationId={list.error instanceof ApiError ? list.error.correlationId : undefined} onRetry={() => void list.refetch()} />
            : list.data?.items.length === 0 ? <EmptyState testID="deliveries-empty" title="Aucune livraison" hint="Aucune livraison ne correspond au filtre. Une livraison naît avec le paiement d'une commande." /> : (
            <>
              <Text variant="small" muted testID="deliveries-count">{list.data?.total} livraison{(list.data?.total ?? 0) > 1 ? 's' : ''} · page {page} sur {pages}</Text>
              {list.data?.items.map((d) => (
                <Card key={d.id} testID={`delivery-row-${d.id}`} accessibilityLabel={t(`Livraison ${d.ticket_number}`)} onPress={() => setSelected(d.id)} style={{ gap: spacing.xs, borderColor: selected === d.id ? colors.accent : colors.border }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                    <Text variant="heading">{d.ticket_number}</Text><Badge label={DELIVERY_LABEL[d.status]} tone={DELIVERY_TONE[d.status]} />
                  </View>
                  <Text variant="small" muted>Commande n° {d.order_id} · {d.customer_name}{d.city ? ` · ${d.city}` : ''}</Text>
                  <Text variant="small">{d.courier_name ? `Livreur : ${d.courier_name}` : 'Non affectée'} · {d.total_quantity} pièce{d.total_quantity > 1 ? 's' : ''}{d.attempts ? ` · ${d.attempts} échec${d.attempts > 1 ? 's' : ''}` : ''}</Text>
                </Card>
              ))}
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                <Button testID="deliveries-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((p) => p - 1)} />
                <Text variant="small" muted>Page {page} / {pages}</Text>
                <Button testID="deliveries-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((p) => p + 1)} />
              </View>
            </>
          )}
          <View style={{ gap: spacing.xs, marginTop: spacing.md }} testID="courier-roster">
            <Text variant="heading">Livreurs</Text>
            {couriers.isError ? <Text muted>Liste des livreurs indisponible.</Text> : (couriers.data ?? []).map((c) => (
              <View key={c.id} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                <Text style={{ flexShrink: 1 }}>{c.display_name}</Text>
                <Text variant="small" muted>{c.active ? (c.available ? 'disponible' : 'indisponible') : 'inactif'} · charge {c.load}/{c.capacity} · zones {c.zones.join(', ')}</Text>
              </View>
            ))}
          </View>
        </View>
        {selected !== null ? <Detail id={selected} couriers={couriers.data ?? []} onClose={() => setSelected(null)} /> : null}
      </View>
    </ScrollView>
  );
}
