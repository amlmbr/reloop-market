/** Section Logistique > Exemplaires : réception, contrôle qualité PASS/FAIL avec grade, historique d'un exemplaire physique (traçabilité A2). */
import React, { useRef, useState } from 'react';
import * as Crypto from 'expo-crypto';
import { View } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, Text, TextField, UnitStatusBadge, formatDateTime, t } from '@reloop/ui';
import { colors, spacing, unitStatus } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';
import { useAllowed, useWarehouses } from '../services/queries';

const STATUSES = ['PENDING_QC', 'IN_STOCK', 'RESERVED', 'INSTALLED', 'REJECTED'];
const CHECKS = [['VISUAL', 'Visuel'], ['FUNCTIONAL', 'Fonctionnel'], ['ELECTRICAL', 'Électrique'], ['PRESSURE', 'Pression'], ['CLEANING', 'Nettoyage']] as const;

/** L'acteur enregistré est l'identifiant Keycloak (UUID) : on l'abrège à l'affichage. */
const who = (a: string) => (a.length > 14 ? `${a.slice(0, 8)}…` : a);

function UnitDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const canWrite = useAllowed('units.write');
  const [type, setType] = useState<string>('FUNCTIONAL');
  const [result, setResult] = useState<'PASS' | 'FAIL'>('PASS');
  const [grade, setGrade] = useState<'A' | 'B' | 'C'>('A');
  const [notes, setNotes] = useState('');
  const q = useQuery({ queryKey: ['unit', id], refetchInterval: 10_000, queryFn: () => api.unit(id) });
  // Même saisie renvoyée (double clic, reprise après coupure) = même clé ; une saisie modifiée ou réussie en change.
  const checkKey = useRef({ form: '', key: '' });
  const check = useMutation({
    mutationFn: () => {
      const body = { check_type: type, result, grade: result === 'PASS' ? grade : undefined, notes: notes.trim() || undefined };
      const form = JSON.stringify([id, body]);
      if (checkKey.current.form !== form) checkKey.current = { form, key: `admin-qc-${Crypto.randomUUID()}` };
      return api.addQualityCheck(id, body, checkKey.current.key);
    },
    onSuccess: () => { checkKey.current = { form: '', key: '' }; setNotes(''); void qc.invalidateQueries({ queryKey: ['unit', id] }); void qc.invalidateQueries({ queryKey: ['units'] }); void qc.invalidateQueries({ queryKey: ['stock-all'] }); void qc.invalidateQueries({ queryKey: ['stock-page'] }); },
  });
  if (q.isLoading) return <LoadingList rows={1} />;
  if (q.isError) return <ErrorState testID="unit-detail-error" message={describeError(q.error)} onRetry={() => void q.refetch()} />;
  const u = q.data!;
  const canCheck = canWrite && (u.status === 'PENDING_QC' || u.status === 'IN_STOCK');
  return (
    <Card testID="unit-detail" style={{ gap: spacing.md, flexGrow: 1, flexBasis: 380, maxWidth: '100%' }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
        <Text variant="heading" testID="unit-detail-serial">{u.serial_number}</Text>
        <UnitStatusBadge status={u.status} />
      </View>
      <Text variant="small" muted>Référence {u.product_id} · entrepôt {u.warehouse_id}{u.grade ? ` · grade ${u.grade}` : ''}{u.origin ? ` · origine : ${u.origin}` : ''}</Text>
      {u.installed_on ? <Text variant="small" testID="unit-installed-on">Installé sur : {u.installed_on}</Text> : null}
      <View testID="unit-checks" style={{ gap: 2 }}>
        <Text variant="heading">Contrôles qualité</Text>
        {u.quality_checks?.length ? u.quality_checks.map((c) => (
          <Text key={c.id} variant="small" muted>{`${formatDateTime(c.checked_at)} · ${c.check_type} · ${c.result}${c.grade ? ` (grade ${c.grade})` : ''} · par ${who(c.inspector)}${c.notes ? ` · ${c.notes}` : ''}`}</Text>
        )) : <Text variant="small" muted>Aucun contrôle.</Text>}
      </View>
      <View testID="unit-history" style={{ gap: 2 }}>
        <Text variant="heading">Historique (immuable)</Text>
        {u.history?.map((h) => <Text key={h.id} variant="small" muted>{`${formatDateTime(h.occurred_at)} · ${h.event_type} · ${h.from_status ?? '—'} → ${h.to_status} · ${who(h.actor)}`}</Text>)}
      </View>
      {canCheck ? (
        <View style={{ gap: spacing.sm }} testID="qc-form">
          <Text variant="heading">Nouveau contrôle</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>{CHECKS.map(([k, l]) => <Button key={k} testID={`qc-type-${k}`} label={l} variant={type === k ? 'primary' : 'secondary'} onPress={() => setType(k)} />)}</View>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
            <Button testID="qc-pass" label="Réussi" variant={result === 'PASS' ? 'primary' : 'secondary'} onPress={() => setResult('PASS')} />
            <Button testID="qc-fail" label="Échoué (rejette l'exemplaire)" variant={result === 'FAIL' ? 'primary' : 'secondary'} onPress={() => setResult('FAIL')} />
          </View>
          {result === 'PASS' ? <View style={{ flexDirection: 'row', gap: spacing.sm }}>{(['A', 'B', 'C'] as const).map((g) => <Button key={g} testID={`qc-grade-${g}`} label={`Grade ${g}`} variant={grade === g ? 'primary' : 'secondary'} onPress={() => setGrade(g)} />)}</View> : null}
          <TextField label="Remarques (facultatif)" value={notes} onChangeText={setNotes} testID="qc-notes" />
          {check.isError ? <Notice tone="danger" testID="qc-error">{describeError(check.error)}</Notice> : null}
          <Button testID="qc-submit" label="Enregistrer le contrôle" loading={check.isPending} onPress={() => check.mutate()} />
          <Text variant="caption" muted>Un contrôle réussi sur un exemplaire en attente le certifie et l'ajoute au stock (+1). Un échec le rejette.</Text>
        </View>
      ) : null}
      <Button testID="unit-detail-close" label="Fermer" variant="ghost" onPress={onClose} />
    </Card>
  );
}

function ReceiveForm({ onClose, onDone }: { onClose: () => void; onDone: (id: string) => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const warehouses = useWarehouses();
  const [productId, setProductId] = useState('');
  const [warehouseId, setWarehouseId] = useState<number | null>(null);
  const [serial, setSerial] = useState('');
  const [origin, setOrigin] = useState('');
  const [local, setLocal] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => {
      const pid = Number(productId);
      if (!Number.isInteger(pid) || pid <= 0) { setLocal('Numéro de référence : entier positif attendu.'); throw new Error('LOCAL'); }
      if (warehouseId === null) { setLocal('Choisissez un entrepôt.'); throw new Error('LOCAL'); }
      if (!serial.trim()) { setLocal('Numéro de série obligatoire.'); throw new Error('LOCAL'); }
      setLocal(null);
      return api.receiveUnit({ product_id: pid, warehouse_id: warehouseId, serial_number: serial.trim(), origin: origin.trim() || undefined });
    },
    onSuccess: (u) => { setSerial(''); void qc.invalidateQueries({ queryKey: ['units'] }); onDone(u.id); },
  });
  const server = m.isError && (m.error as Error).message !== 'LOCAL' ? m.error : null;
  return (
    <Card testID="unit-receive-form" style={{ gap: spacing.md }}>
      <Text variant="heading">Réceptionner un exemplaire</Text>
      <Text variant="caption" muted>L'exemplaire arrive « en attente de contrôle » : il n'est ni vendable ni compté au stock tant qu'un contrôle qualité réussi ne l'a pas certifié.</Text>
      <TextField label="Numéro de référence produit" value={productId} onChangeText={setProductId} testID="unit-product" keyboardType="number-pad" />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
        {warehouses.data?.map((w) => <Button key={w.id} testID={`unit-wh-${w.code}`} label={w.name} variant={warehouseId === w.id ? 'primary' : 'secondary'} onPress={() => setWarehouseId(w.id)} />)}
      </View>
      <TextField label="Numéro de série" value={serial} onChangeText={setSerial} testID="unit-serial" autoCapitalize="characters" />
      <TextField label="Origine (facultatif)" value={origin} onChangeText={setOrigin} testID="unit-origin" />
      {local ? <Notice tone="danger" testID="unit-local-error">{local}</Notice> : null}
      {server ? <Notice tone="danger" testID="unit-error">{describeError(server)}</Notice> : null}
      <View style={{ flexDirection: 'row', gap: spacing.md }}>
        <Button testID="unit-submit" label="Enregistrer la réception" loading={m.isPending} onPress={() => m.mutate()} />
        <Button label="Fermer" variant="ghost" onPress={onClose} />
      </View>
    </Card>
  );
}

export function Units() {
  const api = useApi();
  const canWrite = useAllowed('units.write');
  const [status, setStatus] = useState<string | undefined>();
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);
  const [receiving, setReceiving] = useState(false);
  const q = useQuery({ queryKey: ['units', status, page], placeholderData: (p) => p, refetchInterval: 15_000, queryFn: () => api.units({ status, page, pageSize: 10 }) });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  return (
    <View style={{ gap: spacing.md }}>
      {canWrite ? <View style={{ flexDirection: 'row' }}><Button testID="unit-receive-open" label="Réceptionner un exemplaire" onPress={() => setReceiving(true)} /></View> : null}
      {receiving && canWrite ? <ReceiveForm onClose={() => setReceiving(false)} onDone={(id) => { setReceiving(false); setSelected(id); }} /> : null}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
        <Button testID="ustatus-all" label="Tous" variant={status ? 'secondary' : 'primary'} onPress={() => { setStatus(undefined); setPage(1); }} />
        {STATUSES.map((s) => <Button key={s} testID={`ustatus-${s}`} label={unitStatus[s]?.label ?? s} variant={status === s ? 'primary' : 'secondary'} onPress={() => { setStatus(s); setPage(1); }} />)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg, alignItems: 'flex-start' }}>
        <View style={{ flexGrow: 2, flexBasis: 360, maxWidth: '100%', gap: spacing.sm }}>
          {q.isLoading ? <LoadingList testID="units-loading" /> : q.isError ? <ErrorState testID="units-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />
            : q.data?.items.length === 0 ? <EmptyState testID="units-empty" title="Aucun exemplaire" hint="Aucun exemplaire ne correspond au filtre." /> : (
            <>
              <Text variant="small" muted testID="units-count">{`${q.data?.total} exemplaire(s) · page ${page} sur ${pages}`}</Text>
              {q.data?.items.map((u) => (
                <Card key={u.id} testID={`urow-${u.serial_number}`} accessibilityLabel={t(`Exemplaire ${u.serial_number}`)} onPress={() => setSelected(u.id)} style={{ gap: spacing.xs, borderColor: selected === u.id ? colors.accent : colors.border }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                    <Text variant="heading">{u.serial_number}</Text><UnitStatusBadge status={u.status} />
                  </View>
                  <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
                    <Text variant="small" muted>Réf. {u.product_id} · entrepôt {u.warehouse_id}</Text>
                    {u.grade ? <Badge label={`Grade ${u.grade}`} tone="neutral" /> : null}
                  </View>
                </Card>
              ))}
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                <Button testID="upage-prev" label="Précédent" variant="secondary" disabled={page <= 1} onPress={() => setPage((n) => n - 1)} />
                <Text variant="small" muted>Page {page} / {pages}</Text>
                <Button testID="upage-next" label="Suivant" variant="secondary" disabled={page >= pages} onPress={() => setPage((n) => n + 1)} />
              </View>
            </>
          )}
        </View>
        {selected ? <UnitDetail id={selected} onClose={() => setSelected(null)} /> : null}
      </View>
    </View>
  );
}
