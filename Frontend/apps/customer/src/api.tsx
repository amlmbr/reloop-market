/** Fournisseur du client d'API de la boutique : injecte le jeton Keycloak en mémoire dans chaque appel vers la passerelle. */
import React, { createContext, useContext, useMemo } from 'react';
import { createApiClient, ApiError, type ApiClient } from '@reloop/api-client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { config } from './config';
import { useAuth } from '@reloop/auth';

const Ctx = createContext<ApiClient | null>(null);
export const useApi = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useApi hors ApiProvider');
  return v;
};

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      // Pas de nouvelle tentative automatique sur une erreur métier (4xx) ; une seule sur un incident technique.
      retry: (failures, e) => !(e instanceof ApiError && e.status < 500) && failures < 1,
    },
  },
});

export function ApiProvider({ children }: { children: React.ReactNode }) {
  const { getAccessToken, renew } = useAuth();
  const client = useMemo(() => createApiClient({ baseUrl: config.apiUrl, getToken: getAccessToken, onUnauthorized: renew }), [getAccessToken, renew]);
  return <QueryClientProvider client={queryClient}><Ctx.Provider value={client}>{children}</Ctx.Provider></QueryClientProvider>;
}
