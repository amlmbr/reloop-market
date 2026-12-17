/** Pied de page de la boutique : présentation, aide, informations. Chaque lien mène à une page réelle ; aucune coordonnée, aucun réseau social, aucun formulaire sans traitement. */
import React from 'react';
import { Pressable, View } from 'react-native';
import { router } from 'expo-router';
import { Text, useBreakpoint } from '@reloop/ui';
import { borders, colors, layout, spacing } from '@reloop/design-tokens';
import { config } from '../api/config';

const COLUMNS: { title: string; links: { id: string; label: string; href: string }[] }[] = [
  { title: 'ReLoop Market', links: [{ id: 'about', label: 'Fonctionnement', href: '/about' }, { id: 'catalog', label: 'Catalogue', href: '/catalog' }] },
  { title: 'Aide', links: [{ id: 'help-delivery', label: 'Livraison', href: '/help?topic=delivery' }, { id: 'help-payment', label: 'Paiement', href: '/help?topic=payment' }, { id: 'help-returns', label: 'Annulation et retours', href: '/help?topic=returns' }] },
  { title: 'Informations', links: [{ id: 'privacy', label: 'Confidentialité', href: '/privacy' }, { id: 'terms', label: 'Conditions', href: '/terms' }, { id: 'credits', label: 'Crédits des médias', href: '/credits' }] },
];

export function SiteFooter() {
  const bp = useBreakpoint();
  return (
    <View testID="site-footer" accessibilityRole="summary" style={{ borderTopWidth: borders.thin, borderColor: colors.border, backgroundColor: colors.surface, paddingHorizontal: spacing.lg, paddingVertical: spacing.xl, gap: spacing.lg }}>
      <View style={{ width: '100%', maxWidth: layout.contentMaxWidth, alignSelf: 'center', flexDirection: bp === 'phone' ? 'column' : 'row', gap: spacing.xl }}>
        <View style={{ flex: bp === 'phone' ? undefined : 1.4, gap: spacing.xs }}>
          <Text variant="heading">ReLoop Market</Text>
          <Text variant="small" muted>Pièces, moteurs et équipements de réemploi ou reconditionnés.</Text>
          <Text variant="small" muted testID="footer-contact">{config.contactEmail ? `Contact : ${config.contactEmail}` : "Aucun contact n'est configuré."}</Text>
        </View>
        {COLUMNS.map((c) => (
          <View key={c.title} style={{ flex: bp === 'phone' ? undefined : 1, gap: spacing.xs }}>
            <Text variant="small" style={{ fontWeight: '700' }}>{c.title}</Text>
            {c.links.map((l) => (
              <Pressable key={l.id} testID={`footer-${l.id}`} accessibilityRole="link" onPress={() => router.push(l.href as never)} style={{ minHeight: 36, justifyContent: 'center' }}>
                <Text variant="small" style={{ color: colors.accentStrong, textDecorationLine: 'underline' }}>{l.label}</Text>
              </Pressable>
            ))}
          </View>
        ))}
      </View>
      <Text variant="caption" muted style={{ textAlign: 'center' }}>Environnement de démonstration · données synthétiques · paiement de test ou simulé.</Text>
    </View>
  );
}
