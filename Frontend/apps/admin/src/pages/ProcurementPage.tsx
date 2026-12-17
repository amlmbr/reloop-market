/** Route « /procurement » : aide à la décision (A5 plan d'achats sous budget, A8 prévision de la demande), lue dans repairs-service. */
import React, { useEffect, useState } from 'react';
import { useLocalSearchParams } from 'expo-router';
import { ScrollView, View } from 'react-native';
import { ApiError, describeError } from '@reloop/api-client';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingList, Notice, Sparkline, Text, TextField, formatMoney, useLang } from '@reloop/ui';
import { categoryLabel, colors, spacing } from '@reloop/design-tokens';
import { NoRight, PageHeader } from '../components/Shell';
import { useAllowed, useDemandForecast, usePurchasePlan } from '../services/queries';
import { ProposalsPanel } from '../components/Proposals';

/**
 * Approvisionnements — aide à la décision (extensions A5 et A8). Tout vient de repairs-service : plan d'achats sous budget (sac à dos exact) et prévision de la demande
 * comparée à une moyenne simple. Les hypothèses et les limites sont affichées avec les résultats ; rien n'est commandé ni envoyé à un fournisseur.
 */
export default function ProcurementPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const allowed = useAllowed('recommendations.read');
  // Liens profonds (assistant) : ?budget=2500 préremplit le budget (rien n'est calculé ni validé tant que l'utilisateur ne le demande pas) ; ?draft=<uuid> ouvre un brouillon.
  const params = useLocalSearchParams<{ budget?: string; draft?: string }>();
  const fromLink = Number(params.budget);
  const linkOk = params.budget !== undefined && Number.isFinite(fromLink) && fromLink >= 0 && fromLink <= 200000;
  const [text, setText] = useState(linkOk ? String(fromLink) : '2000');
  const [budget, setBudget] = useState<number | null>(linkOk ? Math.round(fromLink * 100) : 200000);
  useEffect(() => { if (linkOk) { setText(String(fromLink)); setBudget(Math.round(fromLink * 100)); } }, [params.budget]);
  const draftId = params.draft && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(params.draft) ? params.draft.toLowerCase() : undefined;
  const [multi, setMulti] = useState(false);
  const plan = usePurchasePlan(budget, multi);
  const forecast = useDemandForecast();
  const euros = Number(text.replace(',', '.'));
  const valid = Number.isFinite(euros) && euros >= 0 && euros <= 200000;

  if (!allowed) return <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg }}><PageHeader title="Approvisionnements" /><NoRight what="Réservé à l'administration, aux commerciaux, aux analystes et à la logistique." /></ScrollView>;

  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 1100, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Approvisionnements" subtitle="Quoi acheter pour débloquer le plus de réparations, et quelle demande attendre. Aide à la décision : rien n'est commandé." />

      <Card testID="purchase-plan" style={{ gap: spacing.md }}>
        <Text variant="heading">Plan d'achats sous budget</Text>
        <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <TextField style={{ width: 220 }} label="Budget disponible (€)" value={text} onChangeText={setText} keyboardType="numeric" testID="budget-input"
            error={valid ? undefined : 'Entre 0 et 200 000 €'} />
          <Button testID="plan-compute" label="Calculer le plan" disabled={!valid} onPress={() => setBudget(Math.round(euros * 100))} />
          <Button testID="plan-multi" label={multi ? '✓ Pièces complémentaires prises en compte' : 'Prendre en compte les pièces complémentaires'} variant={multi ? 'primary' : 'secondary'} onPress={() => setMulti(!multi)} />
        </View>
        {multi ? <Text variant="caption" muted testID="plan-multi-note">Mode multi-pièces : un dossier n'est compté que si toutes ses pièces (principale et complémentaires) sont couvertes par le stock partagé et les achats. Le brouillon d'achat suit ce même mode : en multi-pièces, il reprend les achats du plan (dossier, référence, quantité, coût) et laisse à part les pièces déjà en stock.</Text> : null}

        {plan.isLoading ? <LoadingList rows={2} testID="plan-loading" /> : plan.isError ? (
          <ErrorState testID="plan-error" message={describeError(plan.error)} correlationId={plan.error instanceof ApiError ? plan.error.correlationId : undefined} onRetry={() => void plan.refetch()} />
        ) : plan.data ? (
          <View style={{ gap: spacing.md }}>
            <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
              <Badge testID="plan-unblocked" label={`${plan.data.requests_unblocked} dossier(s) débloqué(s) sur ${plan.data.requests_considered}`} tone={plan.data.requests_unblocked > 0 ? 'success' : 'neutral'} />
              <Badge testID="plan-total" label={`Coût estimé : ${formatMoney(plan.data.estimated_total_cents)}`} tone="info" />
              <Badge label={`Reste : ${formatMoney(plan.data.budget_left_cents)}`} tone="neutral" />
              {plan.data.served_by_current_stock && plan.data.served_by_current_stock.length > 0 ? <Badge label={`${plan.data.served_by_current_stock.length} dossier(s) déjà servis par le stock`} tone="success" /> : null}
            </View>

            {plan.data.dossiers && plan.data.dossiers.some((d) => d.parts && d.parts.length > 1) ? (
              <View testID="plan-dossiers" style={{ gap: spacing.xs }}>
                <Text variant="small" style={{ fontWeight: '700' }}>Dossiers à plusieurs pièces</Text>
                {plan.data.dossiers.filter((d) => d.parts && d.parts.length > 1).map((d) => (
                  <View key={d.demand_id ?? d.equipment_model} testID={`plan-dossier-${d.demand_id ?? ''}`} style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
                    <Badge label={d.status === 'FUNDED' ? 'Financé' : d.status === 'UNFUNDED' ? 'Non financé' : 'Non planifiable'} tone={d.status === 'FUNDED' ? 'success' : d.status === 'UNFUNDED' ? 'warning' : 'danger'} />
                    <Text variant="small" style={{ flexShrink: 1 }}>Dossier {(d.demand_id ?? '').slice(0, 8)} · {d.equipment_model} · {d.parts!.map((x) => x.sku).join(' + ')}</Text>
                  </View>
                ))}
              </View>
            ) : null}

            {plan.data.lines.length === 0 ? (
              <EmptyState testID="plan-empty" title="Aucun achat à proposer" hint={plan.data.requests_considered === 0 ? "Aucune demande de réparation n'attend de pièce : rien à acheter." : "Aucune référence ne peut être financée avec ce budget, ou aucune n'est compatible. Voir le détail ci-dessous."} />
            ) : plan.data.lines.map((l) => (
              <Card key={l.product_id} testID={`plan-line-${l.sku}`} style={{ gap: spacing.xs }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                  <Text variant="heading" style={{ flexShrink: 1 }}>{l.quantity} × {l.name}</Text>
                  <Text variant="heading" style={{ fontVariant: ['tabular-nums'] }}>{formatMoney(l.total_cents)}</Text>
                </View>
                <Text variant="small" muted>Réf. {l.sku} · {categoryLabel[l.category ?? ''] ?? l.category} · {formatMoney(l.unit_cost_cents)} l'unité (estimation)</Text>
                <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }}>
                  <Badge label={l.compatibility_validated ? 'Compatibilité validée' : 'Compatibilité NON validée : à vérifier'} tone={l.compatibility_validated ? 'success' : 'warning'} />
                </View>
                <Text variant="small">{l.explanation}</Text>
                {l.covers.map((cv) => <Text key={cv.demand_id} variant="caption" muted>Dossier {cv.demand_id.slice(0, 8)} · {cv.equipment_model} · en attente depuis {cv.waiting_days} j</Text>)}
              </Card>
            ))}

            {plan.data.unfunded.length > 0 ? <Notice testID="plan-unfunded" tone="warning">{`${plan.data.unfunded.length} dossier(s) restent sans financement avec ce budget (coût estimé de chacun dans le détail).`}</Notice> : null}
            {plan.data.uncoverable.map((x) => <Notice key={x.demand_id} tone="danger">{`${x.equipment_model} : ${x.reason}.`}</Notice>)}
            <View testID="plan-hypotheses" style={{ gap: 2 }}>
              <Text variant="small" style={{ fontWeight: '700' }}>Hypothèses et limites</Text>
              {plan.data.hypotheses.map((h) => <Text key={h} variant="caption" muted>• {h}</Text>)}
              <Text variant="caption" muted>Méthode : {plan.data.method}.</Text>
            </View>
          </View>
        ) : null}
      </Card>

      <ProposalsPanel budgetEur={budget} openId={draftId} multi={multi} />

      <Card testID="demand-forecast" style={{ gap: spacing.md }}>
        <Text variant="heading">Prévision de la demande par catégorie</Text>
        <Text variant="small" muted>Pièces sorties par semaine (ventes confirmées), prochaine semaine prévue. Le modèle est comparé à la moyenne des 4 dernières semaines sur l'historique : c'est la méthode la plus fiable qui est retenue.</Text>
        {forecast.isLoading ? <LoadingList rows={2} testID="forecast-loading" /> : forecast.isError ? (
          <ErrorState testID="forecast-error" message={describeError(forecast.error)} correlationId={forecast.error instanceof ApiError ? forecast.error.correlationId : undefined} onRetry={() => void forecast.refetch()} />
        ) : forecast.data ? (
          <View style={{ gap: spacing.sm }}>
            {forecast.data.categories.map((c) => (
              <View key={c.category} testID={`forecast-${c.category}`} style={{ gap: spacing.xs, paddingVertical: spacing.sm, borderTopWidth: 1, borderColor: colors.border }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap', alignItems: 'center' }}>
                  <Text variant="heading" style={{ flexShrink: 1 }}>{categoryLabel[c.category] ?? c.category}</Text>
                  <View style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', flexWrap: 'wrap' }}>
                    <Badge label={c.status === 'OK' ? 'Historique suffisant' : 'Historique insuffisant'} tone={c.status === 'OK' ? 'success' : 'warning'} />
                    <Text variant="heading" testID={`forecast-value-${c.category}`} style={{ fontVariant: ['tabular-nums'] }}>{c.forecast_next_week === null || c.forecast_next_week === undefined ? '—' : `${String(c.forecast_next_week).replace('.', ',')} / sem.`}</Text>
                  </View>
                </View>
                <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'center', flexWrap: 'wrap' }}>
                  <View style={{ width: 160 }}>{c.history.length > 1 ? <Sparkline values={c.history} height={36} /> : null}</View>
                  <Text variant="caption" muted style={{ flexShrink: 1 }}>{c.weeks_observed} semaine(s) observée(s){c.method ? ` · méthode retenue : ${c.method}` : ''}{c.mae_model !== undefined ? ` · erreur moyenne : modèle ${String(c.mae_model).replace('.', ',')} contre moyenne ${String(c.mae_baseline).replace('.', ',')}` : ''}</Text>
                </View>
                {c.note ? <Text variant="caption" muted>{c.note}</Text> : null}
                {c.unmet_repair_requests > 0 ? <Badge label={`${c.unmet_repair_requests} demande(s) de réparation non satisfaite(s) en plus des ventes`} tone="info" /> : null}
              </View>
            ))}
            <View testID="forecast-caveats" style={{ gap: 2 }}>
              <Text variant="small" style={{ fontWeight: '700' }}>Limites</Text>
              {forecast.data.caveats.map((c) => <Text key={c} variant="caption" muted>• {c}</Text>)}
            </View>
          </View>
        ) : null}
      </Card>
    </ScrollView>
  );
}
