/** Profil : session Keycloak, raccourcis, déconnexion. */
import React from 'react';
import { Platform } from 'react-native';
import { router } from 'expo-router';
import { Badge, Button, Card, Screen, Text } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import { useAuth } from '@reloop/auth';
import { config } from '../api/config';

export default function Account() {
  const { status, user, signIn, signOut, error } = useAuth();
  return (
    <Screen testID="account">
      <Card style={{ gap: spacing.md }}>
        <Text variant="title">Mon compte</Text>
        {status === 'signedIn' ? (
          <>
            <Badge label="Connecté" tone="success" />
            <Text testID="account-username">Utilisateur : <Text style={{ fontWeight: '700' }}>{user?.username ?? 'inconnu'}</Text></Text>
            <Text variant="caption" muted>Identifiant de compte : {user?.sub}</Text>
            <Text variant="caption" muted>Votre mot de passe est géré par Keycloak : cette application ne le voit ni ne le stocke.</Text>
            <Button testID="signout" label="Se déconnecter" variant="secondary" onPress={() => void signOut()} />
          </>
        ) : status === 'loading' ? (
          <Text muted>Chargement de la session…</Text>
        ) : (
          <>
            <Badge label="Non connecté" tone="neutral" />
            <Button testID="account-signin" label="Se connecter" onPress={() => void signIn()} />
            {error ? <Text style={{ color: '#7F1D1D' }}>{error}</Text> : null}
          </>
        )}
      </Card>
      {status === 'signedIn' ? (
        <Card style={{ gap: spacing.sm }}>
          <Text variant="heading">Raccourcis</Text>
          <Button testID="account-orders" label="Mes commandes" variant="secondary" onPress={() => router.navigate('/orders')} />
          <Button testID="account-help" label="Aide" variant="secondary" onPress={() => router.navigate('/help')} />
        </Card>
      ) : null}
      <Card style={{ gap: spacing.xs }}>
        <Text variant="small" muted>{`Environnement de démonstration · données synthétiques · ${config.paymentProvider === 'stripe' ? 'paiement Stripe en mode test' : 'paiement simulé'}`}</Text>
        <Text variant="caption" muted>API : {config.apiUrl} · plateforme : {Platform.OS}</Text>
      </Card>
    </Screen>
  );
}
