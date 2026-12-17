/** Route « /settings » : session, rôles et déconnexion. */
import React from 'react';
import { ScrollView, View } from 'react-native';
import { useAuth } from '@reloop/auth';
import { Badge, Button, Card, Text, Unavailable, useLang } from '@reloop/ui';
import { colors, spacing } from '@reloop/design-tokens';
import { PageHeader } from '../components/Shell';
import { ReferentialsPanel } from '../components/ReferentialsPanel';
import { roleLabel } from '../contexte/permissions';
import { config } from '../api/config';

export default function SettingsPage() {
  useLang();   // réaffiche montants, dates et textes au changement de langue
  const { user, signOut } = useAuth();
  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, maxWidth: 900, width: '100%', alignSelf: 'center' }}>
      <PageHeader title="Réglages" subtitle="Votre session et la configuration de l'application." />
      <Card testID="settings-session" style={{ gap: spacing.sm }}>
        <Text variant="heading">Session</Text>
        <Text testID="settings-user">Utilisateur : {user?.username ?? 'inconnu'}</Text>
        <View style={{ flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' }} testID="settings-roles">
          {user?.roles.length ? user.roles.map((r) => <Badge key={r} label={roleLabel[r] ?? r} tone="info" />) : <Badge label="Aucun rôle" tone="danger" />}
        </View>
        <Text variant="caption" muted>Les droits viennent des rôles du jeton Keycloak ; l'API les revérifie à chaque appel. Les jetons ne sont conservés qu'en mémoire et se renouvellent automatiquement (15 min).</Text>
        <Button testID="settings-signout" label="Se déconnecter" variant="secondary" onPress={() => void signOut()} />
      </Card>
      <Card style={{ gap: spacing.xs }}>
        <Text variant="heading">Configuration</Text>
        <Text variant="small" muted>Fournisseur d'identité : {config.issuer}</Text>
        <Text variant="small" muted>Client OIDC : {config.clientIdWeb} (Authorization Code + PKCE S256, sans secret)</Text>
        <Text variant="small" muted>API : {config.apiUrl}</Text>
      </Card>
      {user?.roles.includes('admin') ? <ReferentialsPanel /> : null}
      <Unavailable testID="na-users" what="Administration des utilisateurs et des rôles" why="Elle se fait dans la console Keycloak (realm reloop) ; aucun écran de gestion n'est implémenté dans cette application." />
    </ScrollView>
  );
}
