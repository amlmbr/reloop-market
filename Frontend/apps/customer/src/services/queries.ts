/** Requêtes TanStack Query de la boutique. Le catalogue publié se lit avec ou sans session (routes publiques sans session) ; tout le reste exige une session. */
import { useQuery } from '@tanstack/react-query';
import type { Category, ProductSort, Sector } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { useAuth } from '@reloop/auth';

/** Commandes, paniers, devis : sans jeton, aucune requête n'est émise (pas de 401 inutile). */
const useEnabled = () => useAuth().status === 'signedIn';
/** Catalogue : dès que l'état de session est connu ; `guest` choisit la route publique. */
const useCatalogAccess = () => { const { status } = useAuth(); return { ready: status !== 'loading', guest: status !== 'signedIn' }; };

export function useProducts(p: { search: string; category?: Category; sector?: Sector; sort: ProductSort; page: number; pageSize: number }) {
  const api = useApi();
  const { ready, guest } = useCatalogAccess();
  return useQuery({
    queryKey: ['products', guest, p],
    enabled: ready,
    placeholderData: (prev) => prev,
    queryFn: () => (guest ? api.publicProducts(p)
      : api.products({ filter: { search: p.search || undefined, category: p.category, sector: p.sector }, sort: p.sort, page: p.page, pageSize: p.pageSize })),
  });
}

/** Catalogue de la boutique : la disponibilité arrive avec les références (champ GraphQL `availability`). */
export function useShopProducts(p: Parameters<typeof useProducts>[0]) {
  const api = useApi();
  const { ready, guest } = useCatalogAccess();
  return useQuery({
    queryKey: ['shop-products', guest, p],
    enabled: ready,
    staleTime: 5_000,
    placeholderData: (prev) => prev,
    queryFn: () => (guest ? api.publicProducts(p)
      : api.shopProducts({ filter: { search: p.search || undefined, category: p.category, sector: p.sector }, sort: p.sort, page: p.page, pageSize: p.pageSize })),
  });
}

export function useShopProduct(id: number) {
  const api = useApi();
  const { ready, guest } = useCatalogAccess();
  return useQuery({ queryKey: ['shop-product', guest, id], enabled: ready && id > 0, staleTime: 5_000, queryFn: () => (guest ? api.publicProduct(id) : api.shopProduct(id)) });
}

/**
 * Panier et favoris : les références retenues, disponibilité comprise, en une requête GraphQL.
 * `byId` ne contient que les références consultables ; `isGone` n'est vrai que lorsque la réponse porte bien sur la liste actuelle.
 */
export function useShopProductsByIds(ids: number[]) {
  const api = useApi();
  const { ready, guest } = useCatalogAccess();
  const key = [...ids].sort((a, b) => a - b);
  const query = useQuery({ queryKey: ['shop-products-by-ids', guest, key], enabled: ready && key.length > 0, staleTime: 5_000, placeholderData: (prev) => prev,
    queryFn: () => (guest ? Promise.all(key.map((id) => api.publicProduct(id))).then((found) => found.filter((x) => x !== null)) : api.shopProductsByIds(key)) });
  const byId = new Map((query.data ?? []).map((p) => [p.productId, p]));
  const answered = query.isSuccess && !query.isPlaceholderData;
  return { query, byId, isGone: (id: number) => answered && !byId.has(id) };
}

export function useOrders(page: number) {
  const api = useApi();
  const enabled = useEnabled();
  return useQuery({ queryKey: ['orders', page], enabled, placeholderData: (prev) => prev, queryFn: () => api.orders({ page, pageSize: 10 }) });
}

const PENDING = new Set(['PENDING', 'STOCK_RESERVED', 'PAYMENT_PENDING', 'COMPENSATION_PENDING', 'CANCELLING']);
export function useOrder(id: number) {
  const api = useApi();
  const enabled = useEnabled();
  return useQuery({
    queryKey: ['order', id], enabled: enabled && id > 0, queryFn: () => api.order(id),
    refetchInterval: (q) => (q.state.data && PENDING.has(q.state.data.status) ? 3000 : false), // suivi automatique tant que le paiement n'est pas résolu
  });
}

/** Devis serveur du panier (prix avec remises). Sans réponse, l'écran affiche l'estimation sans remise : on n'en calcule aucune ici. */
export function useQuote(lines: { productId: number; quantity: number }[]) {
  const api = useApi();
  const enabled = useEnabled();
  const items = lines.map((l) => ({ product_id: l.productId, quantity: l.quantity })).sort((a, b) => a.product_id - b.product_id);
  return useQuery({ queryKey: ['quote', items], enabled: enabled && items.length > 0, retry: false, staleTime: 5_000, queryFn: () => api.quote(items) });
}
