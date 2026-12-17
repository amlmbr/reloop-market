/** Racine du back-office : fournisseurs d'authentification et d'API, porte d'accès par rôle autour des écrans. */
import React from 'react';
import { Slot, usePathname } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { AuthProvider, configureAuth } from '@reloop/auth';
import { installTheme, installLanguage } from '@reloop/ui';
import { ApiProvider } from '../src/api/ApiProvider';
import { config } from '../src/api/config';
import { Gate } from '../src/components/Shell';

installTheme();   // thème clair / sombre : variables CSS + choix mémorisé, avant le premier rendu
installLanguage();   // français par défaut ; choix mémorisé sur l'appareil
configureAuth({ issuer: config.issuer, clientIdWeb: config.clientIdWeb, clientIdMobile: config.clientIdWeb, scheme: config.scheme });

export default function RootLayout() {
  const path = usePathname();
  return (
    <AuthProvider>
      <ApiProvider>
        <StatusBar style="dark" />
        {path.startsWith('/auth/callback') ? <Slot /> : <Gate><Slot /></Gate>}
      </ApiProvider>
    </AuthProvider>
  );
}
