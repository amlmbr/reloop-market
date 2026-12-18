/** Requêtes TanStack Query du back-office : chaque lecture passe par l'API (jamais de chiffre local) et n'est émise que si le rôle l'autorise (`useAllowed`). */
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '@reloop/auth';
import type { Order, StockLine } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { can, type Action } from '../contexte/permissions';

/** Active une requête seulement si l'utilisateur est connecté ET (côté affichage) autorisé : sinon pas d'appel voué au 403. */
export function useAllowed(action: Action): boolean {
  const { status, user } = useAuth();
  return status === 'signedIn' && can(user?.roles, action);
}

/** Demandes de réparation qui ont des propositions en attente d'une décision (la correspondance automatique les fait passer à MATCHED). */
export function useMatchedRepairs() {
  const api = useApi();
  const enabled = useAllowed('repairs.read');
  return useQuery({ queryKey: ['repairs-matched'], enabled, refetchInterval: 15_000, retry: false, queryFn: () => api.repairs({ status: 'MATCHED', page: 1, pageSize: 5 }) });
}

/** Plan d'achats (A5) : recalculé à la demande pour un budget donné ; aucun cache métier côté client. */
/** `multi` : allocation exacte des dossiers à plusieurs pièces (A5) — un dossier n'est compté que si TOUTES ses pièces sont couvertes. */
export function usePurchasePlan(budgetCents: number | null, multi = false) {
  const api = useApi();
  const enabled = useAllowed('recommendations.read') && budgetCents !== null;
  return useQuery({ queryKey: ['purchase-plan', budgetCents, multi], enabled, retry: false, queryFn: () => api.purchasePlan(budgetCents ?? 0, undefined, multi ? 'multi' : 'single') });
}

export function useDemandForecast() {
  const api = useApi();
  const enabled = useAllowed('recommendations.read');
  return useQuery({ queryKey: ['demand-forecast'], enabled, retry: false, staleTime: 60_000, queryFn: () => api.demandForecast(12) });
}

export const PAID_STATUSES = ['PAID', 'PREPARING', 'SHIPPED', 'DELIVERED'];
const MAX_PAGES = 5; // borne explicite : au-delà, le chiffre est annoncé « partiel »
const MAX_ORDER_PAGES = 15; // commandes : 1 500 sur 2 × la période (une journée chargée de démonstration dépasse 500) ; au-delà, annoncé « partiel » comme avant

/** Commandes d'une période glissante, lues PAGE PAR PAGE dans l'API (aucun cache métier côté client). */
export function useOrdersInPeriod(hours: number) {
  const api = useApi();
  const enabled = useAllowed('orders.read');
  return useQuery({
    // `placeholderData` : au changement de période, les chiffres précédents restent affichés (opacité réduite) jusqu'à l'arrivée des nouveaux : la mise en page ne saute pas.
    queryKey: ['overview-orders', hours], enabled, refetchInterval: 30_000, placeholderData: (prev) => prev,
    queryFn: async () => {
      const from = new Date(Date.now() - hours * 3600_000).toISOString();
      const orders: Order[] = [];
      let total = 0;
      for (let page = 1; page <= MAX_ORDER_PAGES; page++) {
        const r = await api.orders({ from, sort: 'created_asc', page, pageSize: 100 });
        total = r.total;
        orders.push(...r.items);
        if (orders.length >= total) break;
      }
      return { orders, total, partial: orders.length < total, from, fetchedAt: new Date().toISOString(), hours: hours / 2 };   // `hours` : période COURANTE (la lecture couvre 2 × cette durée)
    },
  });
}

export function useAllStock() {
  const api = useApi();
  const enabled = useAllowed('stock.read');
  return useQuery({
    queryKey: ['stock-all'], enabled, refetchInterval: 30_000,
    queryFn: async () => {
      const items: StockLine[] = [];
      let total = 0;
      for (let page = 1; page <= MAX_PAGES; page++) {
        const r = await api.stock({ page, pageSize: 100 });
        total = r.total;
        items.push(...r.items);
        if (items.length >= total) break;
      }
      return { items, total, partial: items.length < total, fetchedAt: new Date().toISOString() };
    },
  });
}

export function useWarehouses() {
  const api = useApi();
  const enabled = useAllowed('warehouses.read');
  return useQuery({ queryKey: ['warehouses'], enabled, refetchInterval: 30_000, queryFn: () => api.warehouses() });
}

/** Alertes calculées par le pipeline (insights-service) : rafraîchies toutes les 10 s ; absentes si le service ou le pipeline est arrêté. */
export function useLiveAlerts() {
  const api = useApi();
  const enabled = useAllowed('insights.read');
  return useQuery({ queryKey: ['live-alerts'], enabled, refetchInterval: 10_000, retry: false, queryFn: async () => ({ items: await api.alerts(), fetchedAt: new Date().toISOString() }) });
}

export function usePipelineStatus() {
  const api = useApi();
  const enabled = useAllowed('insights.read');
  return useQuery({ queryKey: ['pipeline-status'], enabled, refetchInterval: 10_000, retry: false, queryFn: () => api.pipelineStatus() });
}

const OPEN_STATUSES = ['SUBMITTED', 'MATCHED', 'NO_MATCH', 'ACCEPTED'] as const;
/**
 * Vue d'ensemble des réparations : comptes par statut lus par l'API (un `total` par statut, exacts quel que soit le volume) et les 100 dossiers les plus récemment créés
 * (la liste est triée par création : « derniers dossiers » = parmi ceux-là, triés par dernière mise à jour). Rafraîchi toutes les 15 s.
 */
export function useRepairsOverview() {
  const api = useApi();
  const enabled = useAllowed('repairs.read');
  return useQuery({
    queryKey: ['repairs-overview'], enabled, refetchInterval: 15_000, retry: false,
    queryFn: async () => {
      const [list, ...perStatus] = await Promise.all([api.repairs({ page: 1, pageSize: 100 }), ...OPEN_STATUSES.map((s) => api.repairs({ status: s, page: 1, pageSize: 1 }))]);
      const byStatus: Record<string, number> = {};
      OPEN_STATUSES.forEach((s, i) => { byStatus[s] = perStatus[i].total; });
      return { items: list.items, total: list.total, byStatus, open: Object.values(byStatus).reduce((a, b) => a + b, 0), fetchedAt: new Date().toISOString() };
    },
  });
}
