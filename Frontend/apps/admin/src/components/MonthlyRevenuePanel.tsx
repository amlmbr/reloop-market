/** Chiffre d'affaires mensuel (rôles admin et analyst) : somme des jours couverts par les rapports hebdomadaires ; la couverture du mois est toujours dite. */
import React, { useState } from 'react';
import { Platform, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { describeError } from '@reloop/api-client';
import { Button, Card, ErrorState, LoadingList, Notice, Text, formatMoney, t, useLang } from '@reloop/ui';
import { colors, displayLocale, spacing } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';

/** Les six derniers mois, le mois en cours d'abord. */
function lastMonths(now = new Date()): { value: string; label: string }[] {
  return Array.from({ length: 6 }, (_, i) => {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1);
    return { value: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, label: d.toLocaleDateString(displayLocale(), { month: 'long', year: 'numeric' }) };
  });
}

export default function MonthlyRevenuePanel() {
  useLang();
  const api = useApi();
  const months = lastMonths();
  const [month, setMonth] = useState(months[0].value);
  const [problem, setProblem] = useState<string | null>(null);
  const q = useQuery({ queryKey: ['monthly-revenue', month], queryFn: () => api.monthlyRevenue(month) });
  const download = () => {
    api.downloadMonthlyRevenue(month).then((blob) => {
      if (Platform.OS !== 'web') return;
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = `chiffre-affaires-${month}.csv`;
      link.click();
      URL.revokeObjectURL(link.href);
    }).catch((e: unknown) => setProblem(describeError(e)));
  };
  const s = q.data;
  const max = s ? Math.max(1, ...s.days!.map((d) => Math.abs(d.net_cash_cents!))) : 1;
  return (
    <View testID="monthly-panel" style={{ gap: spacing.lg }}>
      <Notice tone="info">Somme des jours du mois pris dans les rapports hebdomadaires courants. Paiements simulés ou en mode test.</Notice>
      <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }} accessibilityRole="radiogroup">
        {months.map((m) => <Button key={m.value} testID={`month-${m.value}`} label={m.label} variant={month === m.value ? 'primary' : 'secondary'} selected={month === m.value} onPress={() => setMonth(m.value)} />)}
      </View>
      {q.isLoading ? <LoadingList rows={2} /> : q.isError ? <ErrorState testID="monthly-error" message={describeError(q.error)} onRetry={() => void q.refetch()} /> : s ? (
        <Card testID="monthly-summary" style={{ gap: spacing.md }}>
          {s.complete
            ? <Text variant="small" testID="monthly-coverage">{t(`Mois complet : ${s.days_covered} jour(s) sur ${s.days_in_month}.`)}</Text>
            : <Notice tone="warning" testID="monthly-coverage">{`${s.days_covered} jour(s) sur ${s.days_in_month} couverts par un rapport : le total est PARTIEL, les autres jours ne sont pas comptés comme des zéros.`}</Notice>}
          {s.days_covered === 0 ? <Text testID="monthly-none">Aucun rapport hebdomadaire ne couvre ce mois : aucun montant à afficher.</Text> : (
            <>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
                {([['gross', 'Encaissements bruts', formatMoney(s.gross_paid_cents!, s.currency!)], ['refunds', 'Remboursements', formatMoney(s.refunds_cents!, s.currency!)],
                  ['net', 'Encaissements nets', formatMoney(s.net_cash_cents!, s.currency!)], ['orders', 'Commandes payées', String(s.paid_orders)]] as const).map(([id, label, value]) => (
                    <View key={id} testID={`monthly-fig-${id}`} style={{ minWidth: 150, flexGrow: 1, flexBasis: 150, gap: 2, padding: spacing.sm, backgroundColor: colors.surfaceAlt, borderRadius: 8 }}>
                      <Text variant="caption" muted>{label}</Text><Text style={{ fontSize: 20, fontWeight: '700' }}>{value}</Text>
                    </View>
                ))}
              </View>
              <View accessibilityLabel={t('Encaissements nets par jour')} style={{ flexDirection: 'row', gap: 2, alignItems: 'flex-end', height: 80 }}>
                {s.days!.map((d) => <View key={d.day} style={{ flex: 1, height: Math.max(2, Math.round((Math.abs(d.net_cash_cents!) / max) * 76)), backgroundColor: d.net_cash_cents! < 0 ? colors.emberStrong : colors.accent, borderRadius: 2 }} />)}
              </View>
              <Text variant="caption" muted testID="monthly-weeks">{t(`Rapports utilisés : ${s.weeks!.map((w) => `${w.week_label} (r${w.revision})`).join(', ')}`)}</Text>
            </>
          )}
          <Button testID="monthly-download" variant="secondary" label="Télécharger en CSV" onPress={download} />
          {problem ? <Notice tone="danger">{problem}</Notice> : null}
        </Card>
      ) : null}
    </View>
  );
}
