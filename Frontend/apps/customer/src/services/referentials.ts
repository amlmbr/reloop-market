/** Secteurs, catégories et natures lus au référentiel du catalogue : la boutique n'a aucune liste écrite en dur. Les libellés statiques servent seulement le temps du chargement. */
import { useQuery } from '@tanstack/react-query';
import { categoryLabel, sectorLabel } from '@reloop/design-tokens';
import type { ReferentialEntry } from '@reloop/shared-types';
import { useAuth } from '@reloop/auth';
import { t, useLang } from '@reloop/ui';
import { useApi } from '../api/ApiProvider';
import { knowReferentials } from './assistantActions';

const fallback = (labels: Record<string, string>): ReferentialEntry[] => Object.entries(labels).map(([code, label], i) => ({ code, label, labelEn: label, priority: i, active: true }));

export function useReferentials() {
  const api = useApi();
  const { status } = useAuth();
  const lang = useLang();
  const guest = status !== 'signedIn';
  const q = useQuery({ queryKey: ['referentials', guest], enabled: status !== 'loading', staleTime: 60_000, queryFn: () => (guest ? api.publicReferentials() : api.referentials()) });
  const sectors = q.data?.sectors.filter((s) => s.active) ?? fallback(sectorLabel);
  const categories = q.data?.categories.filter((c) => c.active) ?? fallback(categoryLabel);
  if (q.data) knowReferentials({ categories: categories.map((c) => c.code), sectors: sectors.map((s) => s.code) });
  const label = (list: ReferentialEntry[], code: string | null | undefined, known: Record<string, string>) => {
    if (!code) return null;
    const entry = list.find((e) => e.code === code);
    const fr = entry?.label ?? known[code] ?? code;
    return lang === 'en' ? (entry?.labelEn && entry.labelEn !== entry.label ? entry.labelEn : t(fr, 'en')) : fr;
  };
  return {
    categories,
    /** Tous les secteurs actifs, avec leur nombre de références publiées. */
    allSectors: q.data ? sectors : [],
    /** Secteurs qui ont des références publiées : ceux qu'on peut réellement explorer (les autres sont accueillis mais vides). */
    sectorsWithProducts: sectors.filter((s) => s.productCount === undefined || s.productCount > 0),
    sectorName: (code: string | null | undefined) => label(sectors, code, sectorLabel),
    categoryName: (code: string | null | undefined) => label(categories, code, categoryLabel),
  };
}
