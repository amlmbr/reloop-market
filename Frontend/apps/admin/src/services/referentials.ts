/** Secteurs, catégories et natures lus au référentiel du catalogue : le back-office n'a aucune liste écrite en dur. Les libellés statiques servent le temps du chargement. */
import { useQuery } from '@tanstack/react-query';
import { categoryLabel, sectorLabel } from '@reloop/design-tokens';
import type { ReferentialEntry } from '@reloop/shared-types';
import { useApi } from '../api/ApiProvider';
import { knowReferentials } from './assistantActions';

const fallback = (labels: Record<string, string>): ReferentialEntry[] => Object.entries(labels).map(([code, label], i) => ({ code, label, labelEn: label, priority: i, active: true }));
const NATURES: Record<string, string> = { PART: 'Pièce', MOTOR: 'Moteur', EQUIPMENT: 'Équipement', MATERIAL: 'Matériel' };

export function useReferentials(enabled = true) {
  const api = useApi();
  const q = useQuery({ queryKey: ['referentials'], enabled, staleTime: 30_000, queryFn: () => api.referentials() });
  const all = { sectors: q.data?.sectors ?? fallback(sectorLabel), categories: q.data?.categories ?? fallback(categoryLabel), natures: q.data?.natures ?? fallback(NATURES) };
  if (q.data) knowReferentials({ categories: all.categories.map((c) => c.code) });
  const name = (list: ReferentialEntry[], code: string | null | undefined) => (code ? list.find((e) => e.code === code)?.label ?? code : null);
  return {
    all,
    sectors: all.sectors.filter((e) => e.active),
    categories: all.categories.filter((e) => e.active),
    natures: all.natures.filter((e) => e.active),
    sectorName: (code: string | null | undefined) => name(all.sectors, code),
    categoryName: (code: string | null | undefined) => name(all.categories, code),
    natureName: (code: string | null | undefined) => name(all.natures, code),
  };
}
