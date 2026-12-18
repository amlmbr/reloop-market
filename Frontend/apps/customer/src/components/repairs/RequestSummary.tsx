/**
 * Récapitulatif « Votre demande » : machine, pièce principale, pièces complémentaires, nombre de catégories (+ panne et budget à l'étape finale).
 * Il se met à jour à chaque choix ; le nombre est annoncé (région « polite »). Sur bureau c'est un panneau à droite du formulaire ; sur téléphone et tablette
 * il est replié dans une feuille ouverte par une barre « Votre demande · N catégories » (voir RepairWizard).
 */
import React from 'react';
import { View } from 'react-native';
import Animated, { FadeIn, FadeOut, LinearTransition, useReducedMotion } from 'react-native-reanimated';
import { Ionicons } from '@expo/vector-icons';
import { categoryLabel, motion, radii, spacing, typography } from '@reloop/design-tokens';
import { Text, formatMoney } from '@reloop/ui';
import { CATEGORY_ICON, MachineImage, serif } from './parts';
import { URGENCY_LABEL, categoryCount, parseBudget, parseQuantity, type Category, type Draft } from '../../services/repairsRules';
import { jade } from './theme';

export const countLabel = (d: Pick<Draft, 'category' | 'extra'>) => {
  const n = categoryCount(d);
  return n === 0 ? 'Toutes catégories' : `${n} catégorie${n > 1 ? 's' : ''}`;
};

function PartRow({ category }: { category: Category }) {
  const reduce = useReducedMotion();
  return (
    <Animated.View entering={reduce ? undefined : FadeIn.duration(motion.fast)} exiting={reduce ? undefined : FadeOut.duration(motion.fast)} layout={reduce ? undefined : LinearTransition.duration(motion.fast)}
      style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md, minHeight: 32 }}>
      <Ionicons name={CATEGORY_ICON[category]} size={22} color={jade.jadeDark} />
      <Text style={{ fontWeight: typography.weight.medium }}>{categoryLabel[category] ?? category}</Text>
    </Animated.View>
  );
}

const Divider = () => <View style={{ height: 1, backgroundColor: jade.line }} />;

export function RequestSummary({ draft, detail, testID = 'rf-summary' }: { draft: Draft; detail?: boolean; testID?: string }) {
  const budget = parseBudget(draft.budget);
  return (
    <View testID={testID} style={{ gap: spacing.md }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md }}>
        <View style={{ backgroundColor: jade.ivory, borderRadius: radii.md, padding: spacing.sm }}><MachineImage width={84} sector={draft.sector} model={draft.model} /></View>
        <View style={{ flex: 1, gap: 2 }}>
          <Text variant="caption" muted>Équipement</Text>
          <Text testID={`${testID}-model`} style={{ fontFamily: serif, fontWeight: typography.weight.bold, fontSize: typography.size.xl }}>{draft.model ?? 'À choisir'}</Text>
          {detail && draft.serial.trim() ? <Text variant="caption" muted>N° de série {draft.serial.trim()}</Text> : null}
        </View>
      </View>
      <Divider />
      <View style={{ gap: spacing.xs }}>
        <Text variant="small" muted>Pièce principale</Text>
        <View testID={`${testID}-main`} style={{ minHeight: 32, justifyContent: 'center' }}>
          {draft.category ? <PartRow category={draft.category} /> : <Text muted>{'Peu importe : toutes catégories'}</Text>}
        </View>
      </View>
      <Divider />
      <View style={{ gap: spacing.xs }}>
        <Text variant="small" muted>Pièces complémentaires</Text>
        <View testID={`${testID}-extra`}>
          {draft.extra.length ? draft.extra.map((c) => <PartRow key={c} category={c} />) : <Text muted>Aucune</Text>}
        </View>
      </View>
      <View testID={`${testID}-count`} accessibilityLiveRegion="polite" style={{ alignSelf: 'flex-start', backgroundColor: jade.jadeSoft, borderRadius: radii.pill, paddingHorizontal: spacing.md, paddingVertical: spacing.xs + 2 }}>
        <Text variant="small" style={{ color: jade.jadeDark, fontWeight: typography.weight.bold }}>{countLabel(draft)}</Text>
      </View>
      {detail ? (
        <>
          <Divider />
          <View style={{ gap: 2 }}>
            <Text variant="small" muted>Panne décrite</Text>
            <Text testID={`${testID}-symptom`} numberOfLines={3}>{draft.symptom.trim() || 'À renseigner'}</Text>
          </View>
          <View style={{ gap: 2 }}>
            <Text variant="small" muted>Quantité · urgence · échéance</Text>
            <Text testID={`${testID}-planning`}>{`${parseQuantity(draft.quantity).ok ? (parseQuantity(draft.quantity) as { value: number }).value : '?'} × · ${URGENCY_LABEL[draft.urgency]} · ${draft.dueDate.trim() || 'sans échéance'}${draft.docs.length ? ` · ${draft.docs.length} document${draft.docs.length > 1 ? 's' : ''}` : ''}`}</Text>
          </View>
          <View style={{ gap: 2 }}>
            <Text variant="small" muted>Budget maximum</Text>
            <Text testID={`${testID}-budget`}>{budget.ok && budget.cents ? formatMoney(budget.cents) : 'Non renseigné'}</Text>
          </View>
        </>
      ) : null}
    </View>
  );
}
