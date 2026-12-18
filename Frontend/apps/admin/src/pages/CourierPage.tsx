/**
 * Route « /courier » : ESPACE LIVREUR, pensé pour le téléphone (grandes cibles, une action par étape). Mes livraisons, détail de la mission, prise en charge, début de livraison,
 * confirmation (jamais plus que la quantité commandée), signalement d'incident et historique personnel. Le livreur ne voit et ne modifie QUE ses missions : le serveur répond
 * « introuvable » pour celles des autres. Pendant que le colis est chez lui, le livreur peut partager sa position (dernière position seulement) ;
 * un trajet de démonstration est proposé et signalé comme SIMULÉ au client. React Native pur ; la connexion mobile utilise le client public `reloop-admin-mobile` (PKCE, sans secret).
 */
import React, { useEffect, useState } from 'react';
import { ScrollView, View } from 'react-native';
import * as Crypto from 'expo-crypto';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, Text, TextField, demoRoute, formatDateTime, useLang, t } from '@reloop/ui';
import { colors, spacing } from '@reloop/design-tokens';
import type { DeliveryDetail } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed } from '../services/queries';
import { DELIVERY_LABEL, DELIVERY_TONE, EVENT_LABEL, INCIDENT_KINDS, INCIDENT_LABEL, courierActions } from '../services/delivery';

type Action = 'pickup' | 'start' | 'confirm' | 'incident';

/** Partage de la position pendant la mission : la vraie (navigateur, avec autorisation) ou un trajet de démonstration signalé comme simulé. S'arrête en quittant la mission. */
function LocationSharing({ id }: { id: number }) {
  const api = useApi();
  const [mode, setMode] = useState<'off' | 'real' | 'demo'>('off');
  const [problem, setProblem] = useState<string | null>(null);
  const [sent, setSent] = useState(0);
  useEffect(() => {
    if (mode === 'off') return undefined;
    let alive = true;
    const send = (p: { latitude: number; longitude: number }, accuracy?: number) => api.reportPosition(id, { ...p, accuracy_m: accuracy, simulated: mode === 'demo' })
      .then(() => { if (alive) { setSent((n) => n + 1); setProblem(null); } })
      .catch((e: unknown) => { if (alive) setProblem(describeError(e)); });
    if (mode === 'demo') {
      let timer: ReturnType<typeof setInterval> | undefined;
      api.deliveryPosition(id).then((tracking) => {
        if (!alive) return;
        if (!tracking.destination) { setProblem('Ville de destination inconnue : pas de trajet de démonstration.'); setMode('off'); return; }
        const route = demoRoute({ latitude: tracking.destination.latitude!, longitude: tracking.destination.longitude! }, 24);
        let i = 0;
        void send(route[0]);
        timer = setInterval(() => { i += 1; if (i >= route.length) { setMode('off'); return; } void send(route[i]); }, 3000);
      }).catch((e: unknown) => { if (alive) setProblem(describeError(e)); });
      return () => { alive = false; if (timer) clearInterval(timer); };
    }
    const geo = (globalThis as { navigator?: { geolocation?: Geolocation } }).navigator?.geolocation;
    if (!geo) { setProblem("La position n'est pas disponible sur cet appareil."); setMode('off'); return undefined; }
    let last = 0;
    const watch = geo.watchPosition((pos) => {
      if (Date.now() - last < 4000) return;
      last = Date.now();
      void send({ latitude: pos.coords.latitude, longitude: pos.coords.longitude }, Math.round(pos.coords.accuracy));
    }, () => { if (alive) { setProblem("Position refusée ou indisponible : autorisez la localisation (connexion sécurisée requise hors de cet ordinateur)."); setMode('off'); } }, { enableHighAccuracy: true, maximumAge: 5000 });
    return () => { alive = false; geo.clearWatch(watch); };
  }, [mode, id]);
  return (
    <View testID="location-sharing" style={{ gap: spacing.sm }}>
      <Text variant="heading">Suivi par le client</Text>
      <Text variant="caption" muted testID="location-state">{mode === 'off' ? "Position non partagée." : mode === 'real' ? 'Votre position est partagée avec le client.' : 'Trajet de démonstration en cours (signalé comme simulé au client).'}{sent ? ` · ${sent} envoi(s)` : ''}</Text>
      {mode === 'off' ? (
        <>
          <Button testID="share-position" label="Partager ma position" onPress={() => { setSent(0); setProblem(null); setMode('real'); }} />
          <Button testID="simulate-route" label="Simuler le trajet (démonstration)" variant="secondary" onPress={() => { setSent(0); setProblem(null); setMode('demo'); }} />
        </>
      ) : <Button testID="stop-sharing" label="Arrêter le partage" variant="secondary" onPress={() => setMode('off')} />}
      {problem ? <Notice tone="danger" testID="location-error">{problem}</Notice> : null}
    </View>
  );
}

function Mission({ id, onClose }: { id: number; onClose: () => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const [receivedBy, setReceivedBy] = useState('');
  const [note, setNote] = useState('');
  const [kind, setKind] = useState<string | null>(null);
  const q = useQuery({ queryKey: ['my-delivery', id], queryFn: () => api.delivery(id), refetchInterval: 8000 });
  const act = useMutation({
    mutationFn: (v: { action: Action; body?: Record<string, unknown> }) => api.deliveryAction(id, v.action, v.body, `courier-${Crypto.randomUUID()}`),
    onSuccess: (d: DeliveryDetail) => { qc.setQueryData(['my-delivery', id], d); setKind(null); setNote(''); setReceivedBy(''); void qc.invalidateQueries({ queryKey: ['my-deliveries'] }); void qc.invalidateQueries({ queryKey: ['my-courier'] }); },
  });
  if (q.isLoading) return <LoadingList rows={1} />;
  if (q.isError) return <ErrorState testID="mission-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />;
  const d = q.data!;
  const del = d.delivery;
  const a = courierActions(del);
  return (
    <Card testID="mission" style={{ gap: spacing.md }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md, flexWrap: 'wrap' }}>
        <Text variant="heading" testID="mission-ticket">{del.ticket_number}</Text>
        <Badge testID="mission-status" label={DELIVERY_LABEL[del.status]} tone={DELIVERY_TONE[del.status]} />
      </View>
      <Text variant="heading" testID="mission-customer">{del.customer_name}</Text>
      <Text testID="mission-address">{d.address_line ?? 'Adresse non renseignée'}</Text>
      <View style={{ gap: spacing.xs }}>
        {d.lines.map((l) => <Text key={l.order_item_id}>{l.quantity} × {l.product_name} <Text variant="caption" muted>({l.product_sku})</Text></Text>)}
      </View>
      {a.retryBlocked ? <Notice tone="warning" testID="mission-blocked">Trois tentatives ont échoué : la logistique décide du retour du colis.</Notice> : null}
      {del.status === 'DELIVERED' ? <Notice tone="success" testID="mission-done">Livraison confirmée{d.delivered_to ? ` (reçue par ${d.delivered_to})` : ''}.</Notice> : null}
      {del.status === 'FAILED_ATTEMPT' && !a.retryBlocked ? <Notice tone="info">Tentative {del.attempts}/3 échouée. Vous pouvez recommencer la livraison.</Notice> : null}

      {del.status === 'PICKED_UP' || del.status === 'IN_DELIVERY' ? <LocationSharing id={id} /> : null}

      <View style={{ gap: spacing.sm }} testID="mission-actions">
        {a.pickup ? <Button testID="mission-pickup" label="Prendre le colis en charge" loading={act.isPending} onPress={() => act.mutate({ action: 'pickup' })} /> : null}
        {a.start ? <Button testID="mission-start" label={del.status === 'FAILED_ATTEMPT' ? 'Nouvelle tentative' : 'Commencer la livraison'} loading={act.isPending} onPress={() => act.mutate({ action: 'start' })} /> : null}
        {a.confirm ? (
          <View style={{ gap: spacing.sm }}>
            <TextField testID="mission-received-by" label="Reçu par (facultatif)" value={receivedBy} onChangeText={setReceivedBy} />
            <Button testID="mission-confirm" label="Confirmer la livraison" loading={act.isPending} onPress={() => act.mutate({ action: 'confirm', body: { received_by: receivedBy.trim() || undefined, note: note.trim() || undefined } })} />
          </View>
        ) : null}
        {a.incident ? (
          <View style={{ gap: spacing.sm }}>
            <Text variant="heading">Signaler un incident</Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }} accessibilityRole="radiogroup" accessibilityLabel={t("Type d'incident")}>
              {INCIDENT_KINDS.map((k) => <Button key={k} testID={`incident-${k}`} label={INCIDENT_LABEL[k]} selected={kind === k} variant={kind === k ? 'primary' : 'secondary'} onPress={() => setKind(k)} />)}
            </View>
            {kind ? <TextField testID="incident-note" label={kind === 'OTHER' ? 'Note (obligatoire)' : 'Note (facultatif)'} value={note} onChangeText={setNote} multiline /> : null}
            <Button testID="mission-incident" label="Envoyer l'incident (la tentative échoue)" variant="secondary" disabled={!kind || (kind === 'OTHER' && !note.trim())} loading={act.isPending}
              onPress={() => act.mutate({ action: 'incident', body: { kind, note: note.trim() || undefined } })} />
          </View>
        ) : null}
        {act.isError ? <Notice tone="danger" testID="mission-action-error">{describeError(act.error)}</Notice> : null}
      </View>

      <View style={{ gap: spacing.xs }} testID="mission-history">
        <Text variant="heading">Historique de la mission</Text>
        {d.events.map((e) => (
          <View key={e.id} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
            <Text style={{ flexShrink: 1 }}>{EVENT_LABEL[e.type] ?? e.type}</Text><Text variant="small" muted>{formatDateTime(e.occurred_at)}</Text>
          </View>
        ))}
      </View>
      <Button testID="mission-close" label="Retour à mes livraisons" variant="ghost" onPress={onClose} />
    </Card>
  );
}

export default function CourierPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const api = useApi();
  const allowed = useAllowed('courier.work');
  const qc = useQueryClient();
  const [view, setView] = useState<'active' | 'history'>('active');
  const [selected, setSelected] = useState<number | null>(null);
  const me = useQuery({ queryKey: ['my-courier'], enabled: allowed, retry: false, refetchInterval: 15_000, queryFn: () => api.myCourier() });
  const list = useQuery({ queryKey: ['my-deliveries', view], enabled: allowed && me.isSuccess, refetchInterval: 10_000,
    queryFn: () => api.deliveries({ state: view === 'active' ? 'ASSIGNED,PICKED_UP,IN_DELIVERY,FAILED_ATTEMPT,RETURNING' : 'DELIVERED,RETURNED,CANCELLED', pageSize: 50 }) });
  const availability = useMutation({ mutationFn: (v: boolean) => api.setMyAvailability(v), onSuccess: (c) => qc.setQueryData(['my-courier'], c) });
  if (!allowed) return <View style={{ padding: spacing.lg }}><PageHeader title="Mes livraisons" /><NoRight what="L'espace livreur est réservé aux comptes livreur." /></View>;
  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 720, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Mes livraisons" subtitle="Vos missions uniquement." />
      {me.isError ? (
        <Notice tone="warning" testID="courier-not-linked">{me.error instanceof ApiError && me.error.status === 403
          ? "Aucun profil livreur n'est rapproché de ce compte. Demandez à l'administration de le créer."
          : describeError(me.error)}</Notice>
      ) : me.data ? (
        <Card testID="courier-profile" style={{ gap: spacing.sm }}>
          <Text variant="heading">{me.data.display_name}</Text>
          <Text variant="small" muted>Zones {me.data.zones.join(', ')} · charge {me.data.load}/{me.data.capacity}</Text>
          <Button testID="courier-availability" label={me.data.available ? 'Je suis disponible — me rendre indisponible' : 'Je suis indisponible — me déclarer disponible'}
            variant={me.data.available ? 'secondary' : 'primary'} loading={availability.isPending} onPress={() => availability.mutate(!me.data!.available)} />
          {availability.isError ? <Notice tone="danger">{describeError(availability.error)}</Notice> : null}
        </Card>
      ) : <LoadingList rows={1} />}

      {selected !== null ? <Mission id={selected} onClose={() => setSelected(null)} /> : me.data ? (
        <>
          <View style={{ flexDirection: 'row', gap: spacing.sm }} accessibilityRole="tablist">
            <Button testID="courier-tab-active" label="En cours" selected={view === 'active'} variant={view === 'active' ? 'primary' : 'secondary'} onPress={() => setView('active')} />
            <Button testID="courier-tab-history" label="Historique" selected={view === 'history'} variant={view === 'history' ? 'primary' : 'secondary'} onPress={() => setView('history')} />
          </View>
          {list.isLoading ? <LoadingList testID="courier-loading" />
            : list.isError ? <ErrorState testID="courier-error" message={describeError(list.error)} onRetry={() => void list.refetch()} />
            : list.data?.items.length === 0 ? <EmptyState testID="courier-empty" title={view === 'active' ? 'Aucune mission en cours' : 'Aucun historique'} hint={view === 'active' ? "Déclarez-vous disponible : la logistique vous affectera des livraisons." : undefined} />
            : list.data?.items.map((d) => (
              <Card key={d.id} testID={`mission-row-${d.id}`} accessibilityLabel={t(`Mission ${d.ticket_number}`)} onPress={() => setSelected(d.id)} style={{ gap: spacing.xs }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                  <Text variant="heading">{d.ticket_number}</Text><Badge label={DELIVERY_LABEL[d.status]} tone={DELIVERY_TONE[d.status]} />
                </View>
                <Text>{d.customer_name}{d.city ? ` · ${d.city}` : ''}</Text>
                <Text variant="small" muted>{d.total_quantity} pièce{d.total_quantity > 1 ? 's' : ''}{d.attempts ? ` · ${d.attempts}/3 échec${d.attempts > 1 ? 's' : ''}` : ''}</Text>
              </Card>
            ))}
        </>
      ) : null}
    </ScrollView>
  );
}
