/** Demande de réparation : propositions expliquées, acceptation ou refus par le client (extension A3/A4). */
import React, { useRef, useState } from 'react';
import { ScrollView, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import * as Crypto from 'expo-crypto';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import { ApiError, describeError } from '@reloop/api-client';
import { assignmentStatus as ASSIGNMENT } from '@reloop/design-tokens';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, ProposalCard, RepairStatusBadge, Screen, Text, formatDateTime, formatMoney, useLang } from '@reloop/ui';
import { categoryLabel, repairStatus, spacing, typography } from '@reloop/design-tokens';
import { serif } from '../components/repairs/parts';
import { jade } from '../components/repairs/theme';
import { SignInGate } from '../components/Common';
import { useApi } from '../api/ApiProvider';

const MESSAGES: Record<string, { tone: 'info' | 'success' | 'warning' | 'danger' | 'neutral'; text: string }> = {
  MATCHED: { tone: 'info', text: "Voici les pièces que nous vous proposons, avec les raisons de chaque choix. Rien n'est réservé tant que vous n'avez pas accepté une proposition." },
  NO_MATCH: { tone: 'neutral', text: "Aucune pièce ne correspond pour le moment. Vous pouvez relancer la recherche plus tard : le stock évolue." },
  SUBMITTED: { tone: 'warning', text: "La recherche n'a pas pu aboutir. Votre demande est enregistrée : relancez la recherche." },
  ACCEPTED: { tone: 'success', text: "Pièce réservée pour votre réparation. L'équipe ReLoop vous contactera pour l'installation. La réservation est rendue au stock si la demande est annulée." },
  COMPLETED: { tone: 'success', text: "La réparation est terminée : la pièce a été installée." },
  CANCELLED: { tone: 'danger', text: "Cette demande a été annulée ; la pièce réservée, le cas échéant, a été rendue au stock." },
};

const STAGE: Record<string, { label: string; tone: 'info' | 'success' | 'warning' | 'neutral' }> = {
  NONE: { label: 'Aucune pièce disponible', tone: 'neutral' }, PROPOSED: { label: 'Pièces proposées', tone: 'info' }, RESERVED: { label: 'Réservée', tone: 'success' }, INSTALLED: { label: 'Installée', tone: 'success' },
};
type Need = { category?: string | null; covered: boolean; stage: string; open_proposals: number };
const URGENCY: Record<string, string> = { LOW: 'Peut attendre', NORMAL: 'Normale', HIGH: 'Haute', CRITICAL: 'Critique' };

/**
 * Couverture par BESOIN (ADR-032) : la pièce principale puis chaque pièce complémentaire sont recherchées, réservées et installées de la même façon. Un besoin passe de
 * « proposée » (rien de réservé) à « réservée » (vous avez accepté) puis « installée » (clôture). La demande n'est entièrement couverte que lorsque TOUS les besoins le sont.
 */
function PartsScope({ r }: { r: { status: string; category?: string | null; additional_categories?: string[]; needs?: Need[]; coverage?: { required: number; covered: number; complete: boolean }; proposals?: { status: string }[] } }) {
  const needs = r.needs ?? [];
  const extras = needs.filter((n, i) => i > 0 || !r.category);   // sans catégorie principale : un besoin unique, déjà décrit par le bloc principal
  const main = needs[0];
  const open = (r.proposals ?? []).filter((p) => p.status === 'PROPOSED').length;
  const outcome = r.status === 'MATCHED' ? `${open} proposition${open > 1 ? 's' : ''} de pièce à examiner`
    : r.status === 'NO_MATCH' ? 'Aucune pièce ne correspond pour le moment' : (repairStatus[r.status]?.label ?? r.status);
  const box = { backgroundColor: jade.surface, borderRadius: 16, borderWidth: 1, borderColor: jade.line, padding: spacing.lg, gap: spacing.xs } as const;
  const h = { fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.lg } as const;
  const extraNeeds = r.category ? needs.slice(1) : [];
  return (
    <View testID="repair-scope" style={{ gap: spacing.md }}>
      <View testID="repair-scope-main" style={box}>
        <Text style={h} accessibilityRole="header">Pièce principale : recherche dans le catalogue et réservation</Text>
        <Text variant="small">Catégorie : <Text variant="small" style={{ fontWeight: typography.weight.bold }}>{r.category ? categoryLabel[r.category] ?? r.category : 'toutes catégories (« Peu importe »)'}</Text></Text>
        {main ? <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}><Badge testID="repair-main-stage" label={STAGE[main.stage]?.label ?? main.stage} tone={STAGE[main.stage]?.tone ?? 'neutral'} /></View> : null}
        <Text variant="small" testID="repair-scope-outcome">Résultat : {outcome}.</Text>
      </View>
      {extraNeeds.length ? (
        <View testID="repair-scope-extra" style={box}>
          <Text style={h} accessibilityRole="header">Pièces complémentaires</Text>
          <View testID="repair-extra-parts" style={{ gap: spacing.xs }}>
            {extraNeeds.map((n) => (
              <View key={n.category ?? '*'} testID={`repair-extra-${n.category}`} style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, flexWrap: 'wrap' }}>
                <Text style={{ fontWeight: typography.weight.bold }}>{n.category ? categoryLabel[n.category] ?? n.category : 'Pièce'}</Text>
                <Badge label={STAGE[n.stage]?.label ?? n.stage} tone={STAGE[n.stage]?.tone ?? 'neutral'} />
              </View>
            ))}
          </View>
          <Text variant="small" muted>Chaque pièce complémentaire est recherchée et réservée comme la pièce principale : vous acceptez une proposition par pièce. Rien n’est réservé avant votre accord.</Text>
        </View>
      ) : <Text variant="caption" muted testID="repair-scope-simple">Demande simple : aucune pièce complémentaire, la recherche ci-dessus couvre toute la demande.</Text>}
      {r.coverage && r.coverage.required > 1 ? (
        <View testID="repair-scope-coverage" style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, flexWrap: 'wrap' }}>
          <Badge label={r.coverage.complete ? 'Entièrement couverte' : 'Couverture partielle'} tone={r.coverage.complete ? 'success' : 'warning'} />
          <Text variant="small" muted style={{ flexShrink: 1 }}>{r.coverage.covered} pièce{r.coverage.covered > 1 ? 's' : ''} sur {r.coverage.required} couverte{r.coverage.covered > 1 ? 's' : ''} : la demande n’est complète que lorsque toutes le sont.</Text>
        </View>
      ) : null}
    </View>
  );
}

export default function RepairPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { id } = useLocalSearchParams<{ id: string }>();
  const { status } = useAuth();
  const api = useApi();
  const qc = useQueryClient();
  const enabled = status === 'signedIn' && !!id;
  const acceptKey = useRef<Record<string, string>>({}); // une clé stable par proposition : un rejeu n'accepte jamais deux fois
  const acceptLock = useRef(false);                    // verrou local : un double clic n'envoie qu'UNE requête de réservation
  const [confirming, setConfirming] = useState(false);
  const q = useQuery({ queryKey: ['repair', id], enabled, refetchInterval: 10_000, queryFn: () => api.repair(id) });
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['repair', id] }); void qc.invalidateQueries({ queryKey: ['repairs'] }); };
  const accept = useMutation({ mutationFn: (pid: string) => api.acceptProposal(id, pid, (acceptKey.current[pid] ??= `accept-${Crypto.randomUUID()}`)), onSuccess: refresh });
  const reject = useMutation({ mutationFn: (pid: string) => api.rejectProposal(id, pid), onSuccess: refresh });
  const rematch = useMutation({ mutationFn: () => api.rematchRepair(id), onSuccess: refresh });
  const cancel = useMutation({ mutationFn: () => api.cancelRepair(id, 'Annulée par le client'), onSuccess: () => { setConfirming(false); refresh(); } });

  if (status !== 'signedIn') return <Screen><SignInGate what="Vos demandes de réparation sont réservées au client connecté." /></Screen>;
  if (q.isLoading) return <Screen><LoadingList rows={2} /></Screen>;
  if (q.isError) {
    const notFound = q.error instanceof ApiError && q.error.status === 404;
    return <Screen>{notFound
      ? <EmptyState testID="repair-missing" title="Demande introuvable" hint="Elle n'existe pas ou ne vous appartient pas." action={<Button label="Mes demandes" onPress={() => router.replace('/repairs')} />} />
      : <ErrorState testID="repair-error" message={describeError(q.error)} correlationId={q.error instanceof ApiError ? q.error.correlationId : undefined} onRetry={() => void q.refetch()} />}</Screen>;
  }
  const r = q.data!;
  const partial = r.status === 'MATCHED' && r.coverage && r.coverage.covered > 0 && !r.coverage.complete;
  const msg = partial ? { tone: 'info' as const, text: `${r.coverage!.covered} pièce${r.coverage!.covered > 1 ? 's' : ''} sur ${r.coverage!.required} réservée${r.coverage!.covered > 1 ? 's' : ''} pour votre réparation. Acceptez une proposition pour chaque pièce restante : la demande n'est complète que lorsque toutes sont couvertes.` } : MESSAGES[r.status];
  const actionError = [accept, reject, rematch, cancel].find((m) => m.isError)?.error;
  const open = ['SUBMITTED', 'MATCHED', 'NO_MATCH', 'ACCEPTED'].includes(r.status);
  return (
    <ScrollView style={{ backgroundColor: jade.ivory }}>
      <Screen testID="repair">
        <Card style={{ gap: spacing.sm }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: spacing.md }}>
            <Text variant="title" testID="repair-title" style={{ fontFamily: serif }}>{r.equipment_model}</Text>
            <RepairStatusBadge status={r.status} />
          </View>
          {r.equipment_serial ? <Text variant="small" muted>Machine n° {r.equipment_serial}</Text> : null}
          <Text>{r.symptom}</Text>
          <Text variant="caption" muted>Demande du {formatDateTime(r.created_at)}{r.budget_cents ? ` · budget ${formatMoney(r.budget_cents)}` : ''}</Text>
          <Text variant="caption" muted testID="repair-planning">Quantité {r.quantity ?? 1} par pièce · urgence {URGENCY[r.urgency ?? 'NORMAL']}{r.due_date ? ` · échéance ${r.due_date}` : ''}{r.overdue ? ' (dépassée)' : ''}{r.documents?.length ? ` · ${r.documents.length} document${r.documents.length > 1 ? 's' : ''} joint${r.documents.length > 1 ? 's' : ''}` : ''}</Text>
        </Card>
        <PartsScope r={r} />
        {msg ? <Notice testID="repair-message" tone={msg.tone}>{msg.text}</Notice> : null}
        {r.match_error ? <Notice testID="repair-match-error" tone="warning">{r.match_error}</Notice> : null}
        {actionError ? <Notice testID="repair-action-error" tone="danger">{describeError(actionError)}</Notice> : null}

        {r.proposals?.length ? (
          <View style={{ gap: spacing.md }}>
            <Text variant="heading">Pièces proposées</Text>
            {r.proposals.map((p, i, all) => (
              <React.Fragment key={p.id}>
                {(r.needs?.length ?? 0) > 1 && (i === 0 || all[i - 1].need_category !== p.need_category) ? <Text variant="small" testID={`need-heading-${p.need_category}`} style={{ fontWeight: typography.weight.bold }}>{p.need_category ? categoryLabel[p.need_category] ?? p.need_category : 'Pièce'}{p.quantity && p.quantity > 1 ? ` × ${p.quantity}` : ''}</Text> : null}
                <ProposalCard p={p as never} canDecide={r.status === 'MATCHED'} busy={accept.isPending && accept.variables === p.id}
                onAccept={() => { if (acceptLock.current) return; acceptLock.current = true; accept.mutate(p.id, { onSettled: () => { acceptLock.current = false; } }); }} onReject={() => reject.mutate(p.id)} />
              </React.Fragment>
            ))}
          </View>
        ) : null}

        {r.excluded?.length ? (
          <Card testID="excluded-list" style={{ gap: spacing.xs }}>
            <Text variant="heading">Pièces examinées mais non proposées</Text>
            <Text variant="caption" muted>Compatibles avec votre machine, mais écartées pour les raisons suivantes ({r.considered_products ?? '?'} références examinées).</Text>
            {r.excluded.map((e) => (
              <View key={e.product_id} testID={`excluded-${e.product_id}`}>
                <Text variant="small">{e.product_name}</Text>
                {e.reasons?.map((reason) => <Text key={reason} variant="caption" muted>{`• ${reason}`}</Text>)}
              </View>
            ))}
          </Card>
        ) : null}

        {open ? (
          <View style={{ flexDirection: 'row', gap: spacing.md, flexWrap: 'wrap' }}>
            {r.status !== 'ACCEPTED' ? <Button testID="rematch" label="Relancer la recherche" variant="secondary" loading={rematch.isPending} onPress={() => rematch.mutate()} /> : null}
            {!confirming ? <Button testID="cancel-repair" label="Annuler la demande" variant="ghost" onPress={() => setConfirming(true)} /> : (
              <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
                <Button testID="cancel-confirm" label="Confirmer l'annulation" loading={cancel.isPending} onPress={() => cancel.mutate()} />
                <Button label="Garder la demande" variant="secondary" onPress={() => setConfirming(false)} />
              </View>
            )}
          </View>
        ) : null}

        {r.assignment ? (
          <Card testID="repair-assignment" style={{ gap: spacing.sm }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: spacing.md }}>
              <Text variant="heading" accessibilityRole="header">Réparateur partenaire</Text>
              <Badge testID="repair-assignment-status" label={ASSIGNMENT[r.assignment.status]?.label ?? r.assignment.status} tone={ASSIGNMENT[r.assignment.status]?.tone ?? 'neutral'} />
            </View>
            <Text testID="repair-assignment-name" style={{ fontWeight: '700' }}>{(r.assignment.repairer as { name?: string }).name}{(r.assignment.repairer as { city?: string }).city ? ` · ${(r.assignment.repairer as { city?: string }).city}` : ''}</Text>
            <Text variant="small">{ASSIGNMENT[r.assignment.status]?.customerText}</Text>
            {['ACCEPTED', 'IN_PROGRESS', 'COMPLETED'].includes(r.assignment.status) ? (
              <Text variant="small" testID="repair-assignment-contact">Contact : {[(r.assignment.repairer as { contact_name?: string }).contact_name, (r.assignment.repairer as { phone?: string }).phone].filter(Boolean).join(' · ') || 'communiqué par l\'équipe ReLoop'}</Text>
            ) : null}
          </Card>
        ) : null}

        <Card testID="repair-history" style={{ gap: spacing.xs }}>
          <Text variant="heading">Historique</Text>
          {r.history?.map((h, i) => (
            <View key={i} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md }}>
              <Text variant="small" style={{ flexShrink: 1 }}>{({ REQUESTED: 'Demande enregistrée', MATCHED: 'Recherche de pièces', ACCEPTED: 'Pièce acceptée et réservée', PROPOSAL_REJECTED: 'Proposition refusée', PROPOSAL_UNAVAILABLE: 'Proposition devenue indisponible', RESERVATION_LOST: 'Réservation perdue : nouvelle recherche', CANCELLED: 'Demande annulée', COMPLETED: 'Réparation terminée', REPAIRER_CONTACTED: 'Réparateur partenaire contacté', REPAIRER_ACCEPTED: 'Le réparateur accepte l\'intervention', REPAIRER_DECLINED: 'Le réparateur n\'est pas disponible', REPAIRER_STARTED: 'Réparation commencée chez le réparateur', REPAIRER_COMPLETED: 'Réparateur : intervention terminée', REPAIRER_CANCELLED: 'Intervention du réparateur annulée' } as Record<string, string>)[h.event_type ?? ''] ?? h.event_type}</Text>
              <Text variant="caption" muted>{h.occurred_at ? formatDateTime(h.occurred_at) : ''}</Text>
            </View>
          ))}
        </Card>
      </Screen>
    </ScrollView>
  );
}
