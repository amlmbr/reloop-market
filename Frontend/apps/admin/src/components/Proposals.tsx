/**
 * Brouillons d'achat (innovation A9) : préparation depuis le plan d'achats, relecture, soumission, approbation LIÉE à la version et à l'empreinte lues, exécution SIMULÉE.
 * Garde-fous visibles : fournisseur simulé, le créateur ne peut pas approuver, une approbation périmée est refusée (409) et demande une relecture. Masquer un bouton n'est pas
 * un contrôle de sécurité : le serveur revérifie rôle, état, version et empreinte.
 */
import React, { useEffect, useRef, useState } from 'react';
import { View } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as Crypto from 'expo-crypto';
import { ApiError, describeError, type PurchaseProposal } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, Text, formatDateTime, formatMoney } from '@reloop/ui';
import { categoryLabel, colors, spacing } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';
import { useAllowed } from '../services/queries';

const TONE = { DRAFT: 'neutral', PENDING_APPROVAL: 'warning', APPROVED: 'info', REJECTED: 'danger', EXECUTING: 'info', COMPLETED: 'success', FAILED: 'danger', EXPIRED: 'neutral' } as const;
const LABEL: Record<string, string> = {
  DRAFT: 'Brouillon', PENDING_APPROVAL: "En attente d'approbation", APPROVED: 'Approuvé', REJECTED: 'Rejeté', EXECUTING: 'En cours', COMPLETED: 'Exécuté (simulé)', FAILED: 'Échec', EXPIRED: 'Expiré',
};

function Detail({ id, onClose }: { id: string; onClose: () => void }) {
  const api = useApi();
  const qc = useQueryClient();
  const canPrepare = useAllowed('proposals.prepare');
  const canApprove = useAllowed('proposals.approve');
  const q = useQuery({ queryKey: ['proposal', id], refetchInterval: 15_000, queryFn: () => api.purchaseProposal(id) });
  const execKey = useRef(`admin-exec-${Crypto.randomUUID()}`);
  const [notice, setNotice] = useState<{ tone: 'success' | 'danger' | 'info'; text: string } | null>(null);
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['proposal', id] }); void qc.invalidateQueries({ queryKey: ['proposals'] }); };
  const fail = (e: unknown) => setNotice({ tone: 'danger', text: e instanceof ApiError && e.code === 'APPROVAL_STALE' ? 'Le contenu a changé depuis votre lecture : relisez le brouillon, puis approuvez la nouvelle version.' : describeError(e) });
  const act = <T,>(fn: (p: PurchaseProposal) => Promise<T>, ok: string) => useMutation({
    mutationFn: async () => fn(q.data!), onSuccess: () => { setNotice({ tone: 'success', text: ok }); refresh(); }, onError: fail,
  });
  const submit = act((p) => api.submitPurchaseProposal(p.id), 'Brouillon soumis à approbation.');
  const approve = act((p) => api.approvePurchaseProposal(p.id, p.version, p.content_hash), 'Brouillon approuvé pour cette version exacte.');
  const reject = act((p) => api.rejectPurchaseProposal(p.id), 'Brouillon rejeté.');
  const exec = act((p) => api.executePurchaseProposal(p.id, execKey.current), "Exécution simulée terminée : aucun fournisseur réel n'a été contacté.");
  const remove = useMutation({ mutationFn: (productId: number) => api.editPurchaseProposal(id, [productId]), onSuccess: () => { setNotice({ tone: 'info', text: 'Ligne retirée : nouvelle version et nouvelle empreinte.' }); refresh(); }, onError: fail });
  useEffect(() => { setNotice(null); }, [id]);

  if (q.isLoading) return <LoadingList rows={2} testID="proposal-loading" />;
  if (q.isError) return <ErrorState testID="proposal-error" message={describeError(q.error)} onRetry={() => void q.refetch()} />;
  const p = q.data!;
  const incomplete = (p.content.coverage ?? []).filter((c) => c.status === 'INCOMPLETE');
  return (
    <Card testID="proposal-detail" style={{ gap: spacing.md }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap', alignItems: 'center' }}>
        <Text variant="heading">Brouillon d'achat {p.id.slice(0, 8)}</Text>
        <Badge testID="proposal-status" label={LABEL[p.status] ?? p.status} tone={TONE[p.status] ?? 'neutral'} />
      </View>
      <Notice tone="info" testID="proposal-simulated">Fournisseur simulé ({p.supplier}) : aucun message n'est envoyé et aucun paiement n'a lieu. Rien n'est commandé sans approbation d'un administrateur autre que le créateur.</Notice>
      {notice ? <Notice tone={notice.tone} testID="proposal-notice">{notice.text}</Notice> : null}
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap', alignItems: 'center' }}>
        <Badge testID="proposal-mode" label={p.content.parts_mode === 'multi' ? 'Plan multi-pièces : toutes les pièces de chaque dossier' : 'Une pièce par dossier (mode historique)'} tone={p.content.parts_mode === 'multi' ? 'success' : 'warning'} />
      </View>
      <Text variant="small" muted>Version {p.version} · empreinte {p.content_hash.slice(0, 12)}… · expire le {formatDateTime(p.expires_at)} · créé par {p.created_by.slice(0, 8)}</Text>
      {incomplete.length ? <Notice tone="danger" testID="proposal-incomplete">{`Ce brouillon ne couvre plus toutes les pièces à acheter de ${incomplete.length} dossier(s) (ligne retirée) : il ne peut pas être soumis. Recréez-le depuis le plan.`}</Notice> : null}
      <View style={{ gap: spacing.xs }}>
        {p.content.lines.length === 0 ? <EmptyState title="Aucune ligne" hint="Aucune référence n'a pu être financée avec ce budget." /> : p.content.lines.map((l) => (
          <View key={l.product_id} testID="proposal-line" style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap', borderTopWidth: 1, borderColor: colors.border, paddingTop: spacing.xs }}>
            <View style={{ flexShrink: 1, gap: 2 }}>
              <Text style={{ flexShrink: 1 }}>{l.sku ?? `Produit ${l.product_id}`} × {l.quantity}{l.covers?.length ? ` — couvre ${l.covers.length} demande(s)` : ''}</Text>
              {(l.covers ?? []).map((c, i) => <Text key={i} variant="caption" muted testID="proposal-line-covers">Dossier {c.demand_id.slice(0, 8)}{c.part_category ? ` · pièce ${categoryLabel[c.part_category] ?? c.part_category}` : ''}</Text>)}
            </View>
            <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center' }}>
              <Text style={{ fontVariant: ['tabular-nums'] }}>{formatMoney(l.unit_cost_cents * l.quantity)}</Text>
              {p.status === 'DRAFT' && canPrepare ? <Button testID="proposal-remove-line" label="Retirer" variant="ghost" loading={remove.isPending} onPress={() => remove.mutate(l.product_id)} /> : null}
            </View>
          </View>
        ))}
        {p.content.coverage?.length ? (
          <View testID="proposal-coverage" style={{ gap: spacing.xs, borderTopWidth: 1, borderColor: colors.border, paddingTop: spacing.xs }}>
            <Text variant="small" style={{ fontWeight: '700' }}>Couverture des dossiers (achat et stock)</Text>
            {p.content.coverage.map((c) => (
              <View key={c.demand_id} testID="proposal-coverage-dossier" style={{ gap: 2 }}>
                <Text variant="small">Dossier {c.demand_id.slice(0, 8)} · {c.equipment_model}{c.status === 'INCOMPLETE' ? ` — INCOMPLET (manque : ${(c.missing ?? []).map((m) => categoryLabel[m] ?? m).join(', ')})` : ''}</Text>
                <View style={{ flexDirection: 'row', gap: spacing.xs, flexWrap: 'wrap' }}>
                  {c.parts.map((x) => <Badge key={x.category} testID={`proposal-part-${x.coverage}`} label={`${categoryLabel[x.category] ?? x.category} · ${x.sku} · ${x.coverage === 'STOCK' ? 'déjà en stock (aucun achat)' : 'à acheter'}`} tone={x.coverage === 'STOCK' ? 'info' : 'success'} />)}
                </View>
              </View>
            ))}
          </View>
        ) : null}
        {p.content.already_covered?.length ? (
          <View testID="proposal-already-covered" style={{ gap: 2 }}>
            <Text variant="small" style={{ fontWeight: '700' }}>Dossiers entièrement couverts par le stock (aucun achat)</Text>
            {p.content.already_covered.map((c) => <Text key={c.demand_id} variant="caption" muted>Dossier {c.demand_id.slice(0, 8)} · {c.equipment_model} · {c.parts.map((x) => x.sku).join(', ')}</Text>)}
          </View>
        ) : null}
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', borderTopWidth: 2, borderColor: colors.border, paddingTop: spacing.xs }}>
          <Text variant="heading">Total estimé (budget {formatMoney(p.content.budget_cents)})</Text><Text variant="heading" testID="proposal-total" style={{ fontVariant: ['tabular-nums'] }}>{formatMoney(p.content.total_cents)}</Text>
        </View>
      </View>
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
        {p.status === 'DRAFT' && canPrepare ? <Button testID="proposal-submit" label="Soumettre à approbation" disabled={incomplete.length > 0} loading={submit.isPending} onPress={() => submit.mutate()} /> : null}
        {p.status === 'PENDING_APPROVAL' && canApprove ? <Button testID="proposal-approve" label="Approuver cette version" loading={approve.isPending} onPress={() => approve.mutate()} /> : null}
        {['DRAFT', 'PENDING_APPROVAL', 'APPROVED'].includes(p.status) && canApprove ? <Button testID="proposal-reject" label="Rejeter" variant="secondary" loading={reject.isPending} onPress={() => reject.mutate()} /> : null}
        {p.status === 'APPROVED' && canApprove ? <Button testID="proposal-execute" label="Exécuter (simulation)" loading={exec.isPending} onPress={() => exec.mutate()} /> : null}
        <Button testID="proposal-close" label="Fermer" variant="ghost" onPress={onClose} />
      </View>
      {p.events?.length ? (
        <View style={{ gap: 2 }}>
          <Text variant="small" style={{ fontWeight: '700' }}>Historique</Text>
          {p.events.map((e, i) => <Text key={i} variant="caption" muted>{formatDateTime(e.occurred_at)} · {e.event_type} · {e.actor.slice(0, 8)}</Text>)}
        </View>
      ) : null}
    </Card>
  );
}

export function ProposalsPanel({ budgetEur, openId, multi = false }: { budgetEur: number | null; openId?: string; multi?: boolean }) {
  const api = useApi();
  const qc = useQueryClient();
  const canRead = useAllowed('proposals.read');
  const canPrepare = useAllowed('proposals.prepare');
  const [selected, setSelected] = useState<string | null>(openId ?? null);
  const [error, setError] = useState<string | null>(null);
  const createKey = useRef(`admin-prop-${Crypto.randomUUID()}`);
  useEffect(() => { if (openId) setSelected(openId); }, [openId]);
  const list = useQuery({ queryKey: ['proposals'], enabled: canRead, refetchInterval: 20_000, queryFn: () => api.purchaseProposals() });
  const create = useMutation({
    mutationFn: () => api.createPurchaseProposal((budgetEur ?? 0) / 100, createKey.current, multi ? 'multi' : 'single'),
    onSuccess: (r) => { createKey.current = `admin-prop-${Crypto.randomUUID()}`; setError(null); setSelected(r.proposal_id); void qc.invalidateQueries({ queryKey: ['proposals'] }); },
    onError: (e) => setError(describeError(e)),
  });
  if (!canRead) return null;
  return (
    <Card testID="purchase-proposals" style={{ gap: spacing.md }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap', alignItems: 'center' }}>
        <Text variant="heading">Brouillons d'achat</Text>
        {canPrepare ? <Button testID="proposal-create" label={`Préparer un brouillon${budgetEur !== null ? ` (${formatMoney(budgetEur)})` : ''}${multi ? ' · multi-pièces' : ''}`} disabled={budgetEur === null || create.isPending} loading={create.isPending} onPress={() => create.mutate()} /> : null}
      </View>
      <Text variant="small" muted>Un brouillon fige le plan d'achats sous budget (le mode choisi plus haut : une pièce par dossier ou multi-pièces). Il doit être soumis, puis approuvé par un administrateur différent du créateur, avant une exécution simulée.</Text>
      {error ? <Notice tone="danger" testID="proposal-create-error">{error}</Notice> : null}
      {selected ? <Detail id={selected} onClose={() => setSelected(null)} /> : null}
      {list.isLoading ? <LoadingList rows={2} /> : list.isError ? <ErrorState message={describeError(list.error)} onRetry={() => void list.refetch()} /> : (
        list.data?.items.length ? (
          <View style={{ gap: spacing.xs }}>
            {list.data.items.map((x) => (
              <View key={x.id} testID="proposal-row" style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
                <Badge label={LABEL[x.status] ?? x.status} tone={TONE[x.status] ?? 'neutral'} />
                <Text style={{ flexShrink: 1 }}>{x.id.slice(0, 8)} · {formatMoney(x.content?.total_cents ?? 0)}</Text>
                <Button testID="proposal-open" label="Ouvrir" variant="ghost" onPress={() => setSelected(x.id)} />
              </View>
            ))}
          </View>
        ) : <Text variant="small" muted testID="proposals-empty">Aucun brouillon pour l'instant.</Text>
      )}
    </Card>
  );
}
