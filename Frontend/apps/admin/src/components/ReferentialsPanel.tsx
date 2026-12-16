/**
 * Secteurs d'activité (référentiel) : ajout et activation par l'administration, sans redéploiement. « Références publiées » distingue les secteurs PRÉSENTS au catalogue
 * de ceux que la plateforme peut seulement accueillir. Le serveur contrôle le droit ; masquer ce panneau n'est pas un contrôle.
 */
import React, { useState } from 'react';
import { View } from 'react-native';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { describeError } from '@reloop/api-client';
import { Badge, Button, Card, Notice, Text, TextField } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import { useApi } from '../api/ApiProvider';
import { useReferentials } from '../services/referentials';

export function ReferentialsPanel() {
  const api = useApi();
  const qc = useQueryClient();
  const ref = useReferentials();
  const [code, setCode] = useState('');
  const [label, setLabel] = useState('');
  const done = () => { void qc.invalidateQueries({ queryKey: ['referentials'] }); };
  const add = useMutation({ mutationFn: () => api.addReferential('sector', { code: code.trim().toLowerCase(), label: label.trim() }), onSuccess: () => { setCode(''); setLabel(''); done(); } });
  const toggle = useMutation({ mutationFn: (e: { code: string; active: boolean }) => api.changeReferential('sector', e.code, { active: !e.active }), onSuccess: done });
  return (
    <Card testID="referentials-panel" style={{ gap: spacing.sm }}>
      <Text variant="heading">Secteurs d'activité</Text>
      <Text variant="caption" muted>ReLoop Market accueille plusieurs secteurs, avec priorité à l'automobile et à l'aéronautique. Un secteur désactivé n'est plus proposé ; les fiches qui le portent le gardent.</Text>
      {ref.all.sectors.map((s) => (
        <View key={s.code} testID={`ref-sector-${s.code}`} style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.sm, flexWrap: 'wrap' }}>
          <Text variant="small">{s.label} <Text variant="caption" muted>({s.code})</Text></Text>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm }}>
            <Badge label={s.productCount ? `${s.productCount} référence(s) publiée(s)` : 'Aucune référence publiée'} tone={s.productCount ? 'success' : 'neutral'} />
            <Button testID={`ref-toggle-${s.code}`} label={s.active ? 'Désactiver' : 'Activer'} variant="ghost" accessibilityLabel={`${s.active ? 'Désactiver' : 'Activer'} le secteur ${s.label}`} onPress={() => toggle.mutate(s)} />
          </View>
        </View>
      ))}
      <TextField label="Code (minuscules, ex. medical)" value={code} onChangeText={setCode} testID="ref-code" autoCapitalize="none" />
      <TextField label="Nom affiché" value={label} onChangeText={setLabel} testID="ref-label" />
      {add.isError || toggle.isError ? <Notice tone="danger" testID="ref-error">{describeError(add.error ?? toggle.error)}</Notice> : null}
      <Button testID="ref-add" label="Ajouter le secteur" variant="secondary" disabled={!code.trim() || !label.trim()} loading={add.isPending} onPress={() => add.mutate()} />
    </Card>
  );
}
