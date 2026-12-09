/** Fournisseur du client d'API du back-office : injecte le jeton Keycloak en mémoire dans chaque appel vers la passerelle. */
import React, { createContext, useContext, useMemo } from 'react';
import { createApiClient, ApiError, type ApiClient } from '@reloop/api-client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import { config } from './config';

const Ctx = createContext<ApiClient | null>(null);
export const useApi = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useApi hors ApiProvider');
  return v;
};

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 10_000, retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 1 } },
});

export function ApiProvider({ children }: { children: React.ReactNode }) {
  const { getAccessToken, renew } = useAuth();
  const client = useMemo(() => createApiClient({ baseUrl: config.apiUrl, getToken: getAccessToken, onUnauthorized: renew }), [getAccessToken, renew]);
  return <QueryClientProvider client={queryClient}><Ctx.Provider value={client}>{children}</Ctx.Provider></QueryClientProvider>;
}

export { queryClient };
