/** Mes réparations : nouvelle demande en trois étapes (Équipement, Pièces, Détails), rail « Pour votre atelier » et liste des demandes (extension A1, refonte d'après les maquettes). */
import type { Category as RepairCategory } from '../services/repairsRules';   // le dépôt de réparation ne traite que les cinq catégories appariées
import React, { useState } from 'react';
import { ScrollView, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import { ApiError, describeError } from '@reloop/api-client';
import { Card, EmptyState, ErrorState, LoadingList, RepairStatusBadge, Screen, Text, formatDateTime, useLang, t } from '@reloop/ui';
import { categoryLabel, layout, spacing, typography } from '@reloop/design-tokens';
import { SignInGate } from '../components/Common';
import { useApi } from '../api/ApiProvider';
import { WorkshopRail } from '../components/Recommendations';
import { RepairWizard } from '../components/repairs/RepairWizard';
import { AskAssistantButton } from '../components/AssistantPanel';
import type { Category } from '@reloop/shared-types';
import { serif } from '../components/repairs/parts';
import { jade } from '../components/repairs/theme';

export default function Repairs() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { status } = useAuth();
  const api = useApi();
  const enabled = status === 'signedIn';
  const [model, setModel] = useState<string | null>(null);
  const params = useLocalSearchParams<{ new?: string; equipment_model?: string; category?: string; symptom?: string; budget?: string; sector?: string }>();
  // Préremplissage proposé par l'assistant (action « prefill_draft ») : revalidé ici, relu et envoyé par le client lui-même ; rien n'est créé tant qu'il n'a pas validé le formulaire.
  const CATS = ['PUMP', 'ELECTRONIC_BOARD', 'MOTOR', 'SENSOR', 'ACCESSORY'];
  const prefill = params.new === '1' ? {
    model: params.equipment_model ? params.equipment_model.slice(0, 80) : null, category: (params.category && CATS.includes(params.category) ? params.category : null) as RepairCategory | null,
    sector: params.sector && /^[A-Z][A-Z0-9_]{1,39}$/.test(params.sector) ? params.sector : null,
    symptom: (params.symptom ?? '').slice(0, 300), budget: params.budget && /^\d{1,6}$/.test(params.budget) ? params.budget : '',
  } : undefined;
  const list = useQuery({ queryKey: ['repairs'], enabled, refetchInterval: 15_000, queryFn: () => api.repairs({ pageSize: 50 }) });

  if (status !== 'signedIn') return <Screen><SignInGate what="Vos demandes de réparation sont réservées au client connecté." /></Screen>;
  return (
    <ScrollView style={{ backgroundColor: jade.ivory }} keyboardShouldPersistTaps="handled" contentContainerStyle={{ flexGrow: 1 }}>
      <View testID="repairs" style={{ width: '100%', maxWidth: layout.contentMaxWidth, alignSelf: 'center', padding: spacing.lg, gap: spacing.xl }}>
        <AskAssistantButton testID="ask-assistant-repairs" prompt="Aide-moi à préparer une demande de réparation" context="Mes réparations" label="Préparer ma demande avec l'assistant" />
        <RepairWizard key={prefill ? JSON.stringify(prefill) : 'blank'} enabled={enabled} onModelChange={setModel} prefill={prefill} />

        <WorkshopRail enabled={enabled} equipmentModel={model} />

        <View style={{ gap: spacing.md }}>
          <Text accessibilityRole="header" style={{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xxl }}>Mes demandes</Text>
          {list.isLoading ? <LoadingList testID="repairs-loading" /> : list.isError ? (
            <ErrorState testID="repairs-error" message={describeError(list.error)} correlationId={list.error instanceof ApiError ? list.error.correlationId : undefined} onRetry={() => void list.refetch()} />
          ) : list.data?.items.length === 0 ? <EmptyState testID="repairs-empty" title="Aucune demande" hint="Vos demandes de réparation apparaîtront ici." /> : (
            <View style={{ gap: spacing.sm }}>
              {list.data?.items.map((r) => (
                <Card key={r.id} testID={`repair-row-${r.id}`} accessibilityLabel={t(`Demande ${r.equipment_model}`)} onPress={() => router.push({ pathname: '/repairs/[id]', params: { id: r.id } })}
                  style={{ gap: spacing.xs, borderColor: jade.line, shadowOpacity: 0 }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md, flexWrap: 'wrap' }}>
                    <Text style={{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xl, flexShrink: 1 }}>{r.equipment_model}</Text><RepairStatusBadge status={r.status} />
                  </View>
                  <Text variant="small" muted numberOfLines={2}>{r.symptom}</Text>
                  {r.category ? <Text variant="caption" muted testID={`repair-row-parts-${r.id}`}>{[r.category, ...(r.additional_categories ?? [])].map((c) => categoryLabel[c] ?? c).join(' · ')}</Text> : null}
                  <Text variant="caption" muted>Créée le {formatDateTime(r.created_at)}</Text>
                </Card>
              ))}
            </View>
          )}
        </View>
      </View>
    </ScrollView>
  );
}
