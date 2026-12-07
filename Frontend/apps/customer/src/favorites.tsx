/** Favoris : persistance locale par compte (identifiants de produit seulement) ; pas de persistance serveur. */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { useAuth } from '@reloop/auth';

/**
 * Favoris : ajout UX (hors exigences du sujet). Persistance LOCALE à l'appareil, rangée par compte (identifiant Keycloak `sub`, ou « anon » pour un visiteur)
 * afin que deux comptes d'un même poste ne voient pas la liste l'un de l'autre. On ne stocke que des identifiants de produit : aucune donnée sensible.
 * Une persistance serveur (propriété et droits) demanderait un nouvel endpoint : voir docs/design/responsive-and-motion.md (non implémenté).
 */
interface FavoritesValue { ids: number[]; count: number; has: (id: number) => boolean; toggle: (id: number) => void; ready: boolean }
const Ctx = createContext<FavoritesValue | null>(null);
export const useFavorites = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useFavorites hors FavoritesProvider');
  return v;
};

const MAX = 200;

export function FavoritesProvider({ children }: { children: React.ReactNode }) {
  const { status, user } = useAuth();
  const owner = status === 'signedIn' && user?.sub ? user.sub : 'anon';
  const key = `reloop.favorites.v1.${owner}`;
  const [ids, setIds] = useState<number[]>([]);
  const [loadedKey, setLoadedKey] = useState<string | null>(null);

  useEffect(() => {
    if (status === 'loading') return undefined;
    let live = true;
    setLoadedKey(null);
    AsyncStorage.getItem(key).then((raw) => {
      if (!live) return;
      try { setIds(raw ? (JSON.parse(raw) as number[]).filter((n) => Number.isInteger(n) && n > 0).slice(0, MAX) : []); } catch { setIds([]); }
    }).finally(() => { if (live) setLoadedKey(key); });
    return () => { live = false; };
  }, [key, status]);

  useEffect(() => { if (loadedKey === key) void AsyncStorage.setItem(key, JSON.stringify(ids)); }, [ids, key, loadedKey]);

  const toggle = useCallback((id: number) => setIds((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [id, ...cur].slice(0, MAX))), []);
  const value = useMemo<FavoritesValue>(() => ({ ids, count: ids.length, has: (id) => ids.includes(id), toggle, ready: loadedKey === key }), [ids, toggle, loadedKey, key]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
