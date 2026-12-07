/** Requêtes TanStack Query de la boutique (catalogue, disponibilité, commandes) : aucune requête sans session. */
import { useQuery } from '@tanstack/react-query';
import type { Category, ProductSort, Sector } from '@reloop/shared-types';
import { useApi } from './api';
import { useAuth } from '@reloop/auth';

/** Toutes les requêtes exigent une session : sans jeton, aucune requête n'est émise (pas de 401 inutile). */
const useEnabled = () => useAuth().status === 'signedIn';

export function useProducts(p: { search: string; category?: Category; sector?: Sector; sort: ProductSort; page: number; pageSize: number }) {
  const api = useApi();
  const enabled = useEnabled();
  return useQuery({
    queryKey: ['products', p],
    enabled,
    placeholderData: (prev) => prev,
    queryFn: () => api.products({ filter: { search: p.search || undefined, category: p.category, sector: p.sector }, sort: p.sort, page: p.page, pageSize: p.pageSize }),
  });
}

export function useProduct(id: number) {
  const api = useApi();
  const enabled = useEnabled();
  return useQuery({ queryKey: ['product', id], enabled: enabled && id > 0, queryFn: () => api.product(id) });
}

/** Disponibilité lue à l'API Stock (jamais dans MongoDB, qui ne porte aucun stock). */
export function useAvailability(ids: number[]) {
  const api = useApi();
  const enabled = useEnabled();
  const key = [...ids].sort((a, b) => a - b);
  return useQuery({ queryKey: ['availability', key], enabled: enabled && key.length > 0, queryFn: () => api.availability(key), staleTime: 5_000 });
}

export function useOrders(page: number) {
  const api = useApi();
  const enabled = useEnabled();
  return useQuery({ queryKey: ['orders', page], enabled, placeholderData: (prev) => prev, queryFn: () => api.orders({ page, pageSize: 10 }) });
}

const PENDING = new Set(['PENDING', 'STOCK_RESERVED', 'PAYMENT_PENDING', 'COMPENSATION_PENDING']);
export function useOrder(id: number) {
  const api = useApi();
  const enabled = useEnabled();
  return useQuery({
    queryKey: ['order', id], enabled: enabled && id > 0, queryFn: () => api.order(id),
    refetchInterval: (q) => (q.state.data && PENDING.has(q.state.data.status) ? 3000 : false), // suivi automatique tant que le paiement n'est pas résolu
  });
}
