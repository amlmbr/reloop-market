/** Panier local (AsyncStorage) : estimation d'affichage ; le serveur relit prix et stock à la commande. */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Crypto from 'expo-crypto';
import { useAuth } from '@reloop/auth';
import { useApi } from '../api/ApiProvider';

/** Le prix du panier est une ESTIMATION d'affichage (instantané au moment de l'ajout). Au paiement, le serveur relit les prix et calcule le total. */
export interface CartLine { productId: number; sku: string; name: string; priceCents: number; quantity: number }

interface CartValue {
  lines: CartLine[];
  count: number;
  estimatedTotalCents: number;
  add: (line: Omit<CartLine, 'quantity'>, quantity?: number) => void;
  setQuantity: (productId: number, quantity: number) => void;
  remove: (productId: number) => void;
  clear: () => void;
  ready: boolean;
}

const KEY = 'reloop.cart.v1';
const MAX_QTY = 10000;
/** Délai de regroupement : une rafale de clics sur « + » n'envoie qu'un signal, celui de l'état final du panier. */
const REPORT_DELAY_MS = 2000;
const MAX_REPORTED_LINES = 50;
const Ctx = createContext<CartValue | null>(null);
export const useCart = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useCart hors CartProvider');
  return v;
};

export function CartProvider({ children }: { children: React.ReactNode }) {
  const [lines, setLines] = useState<CartLine[]>([]);
  const [ready, setReady] = useState(false);
  const api = useApi();
  const { status } = useAuth();
  const reported = useRef<string | null>(null);   // dernier état connu du serveur (ou état restauré au chargement : ouvrir la boutique n'est pas une activité de panier)

  useEffect(() => {
    AsyncStorage.getItem(KEY).then((raw) => {
      try { if (raw) setLines((JSON.parse(raw) as CartLine[]).filter((l) => l.productId > 0 && l.quantity > 0)); } catch { /* panier illisible : on repart de zéro */ }
    }).finally(() => setReady(true));
  }, []);
  useEffect(() => { if (ready) void AsyncStorage.setItem(KEY, JSON.stringify(lines)); }, [lines, ready]);

  // Activité du panier (ADR-039) : après un changement, l'état est signalé au serveur, qui publie l'événement `cart.updated` ; sans lui, aucune alerte « panier abandonné » ne
  // peut exister. Seulement connecté (le client est celui du jeton), sans prix, regroupé, et SILENCIEUX en cas d'échec : un incident de suivi ne doit jamais gêner un achat.
  useEffect(() => {
    if (!ready || status !== 'signedIn') return;
    const items = lines.slice(0, MAX_REPORTED_LINES).map((l) => ({ product_id: l.productId, quantity: l.quantity }));
    const signature = JSON.stringify(items);
    if (reported.current === null) { reported.current = signature; return; }
    if (signature === reported.current) return;
    const timer = setTimeout(() => {
      api.recordCartActivity(items, `cart-${Crypto.randomUUID()}`).then(() => { reported.current = signature; }).catch(() => { /* suivi indisponible : sans conséquence pour le client */ });
    }, REPORT_DELAY_MS);
    return () => clearTimeout(timer);
  }, [lines, ready, status, api]);

  const add = useCallback<CartValue['add']>((line, quantity = 1) => {
    setLines((cur) => {
      const found = cur.find((l) => l.productId === line.productId);
      if (found) return cur.map((l) => (l.productId === line.productId ? { ...l, priceCents: line.priceCents, quantity: Math.min(MAX_QTY, l.quantity + quantity) } : l));
      return [...cur, { ...line, quantity: Math.min(MAX_QTY, quantity) }];
    });
  }, []);
  const setQuantity = useCallback((id: number, q: number) =>
    setLines((cur) => (q <= 0 ? cur.filter((l) => l.productId !== id) : cur.map((l) => (l.productId === id ? { ...l, quantity: Math.min(MAX_QTY, q) } : l)))), []);
  const remove = useCallback((id: number) => setLines((cur) => cur.filter((l) => l.productId !== id)), []);
  const clear = useCallback(() => setLines([]), []);

  const value = useMemo<CartValue>(() => ({
    lines, ready, add, setQuantity, remove, clear,
    count: lines.reduce((n, l) => n + l.quantity, 0),
    estimatedTotalCents: lines.reduce((n, l) => n + l.quantity * l.priceCents, 0),
  }), [lines, ready, add, setQuantity, remove, clear]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
