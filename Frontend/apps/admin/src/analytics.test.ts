/** Tests des calculs du tableau de bord (séries, variations, entonnoir, carte de chaleur) : fonctions pures, sans réseau. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { bucketOrders, delta, formatDelta, funnel, heatmap, kpis, splitPeriods, statusDistribution, type OrderLite } from './analytics.ts';

const NOW = Date.parse('2026-11-04T12:30:00Z');
const o = (id: number, status: string, cents: number, iso: string): OrderLite => ({ id, status, total_cents: cents, created_at: iso });

const orders = [
  o(1, 'PAID', 10000, '2026-11-04T11:10:00Z'),
  o(2, 'DELIVERED', 20000, '2026-11-04T11:40:00Z'),
  o(3, 'PAYMENT_FAILED', 5000, '2026-11-04T10:05:00Z'),
  o(4, 'CANCELLED', 7000, '2026-11-04T09:15:00Z'),
  o(5, 'SHIPPED', 30000, '2026-11-03T20:00:00Z'),
];

test('buckets: une tranche par heure, vides conservées, chiffre d\'affaires = commandes payées seulement', () => {
  const b = bucketOrders(orders, 6, NOW);
  assert.equal(b.length, 6);
  assert.equal(b.reduce((n, x) => n + x.orders, 0), 4); // la commande du 03/11 20 h est hors fenêtre de 6 h
  assert.equal(b.reduce((n, x) => n + x.revenue, 0), 30000);
  assert.ok(b.some((x) => x.orders === 0));
  assert.ok(b.every((x, i) => i === 0 || x.start > b[i - 1].start));
});

test('buckets: au-delà de 48 h, tranches d\'un jour', () => {
  const b = bucketOrders(orders, 24 * 7, NOW);
  assert.equal(b.length, 7);
  assert.equal(b.reduce((n, x) => n + x.orders, 0), 5);
});

test('kpis: panier moyen indisponible sans commande payée', () => {
  assert.deepEqual(kpis([]), { orders: 0, revenue: 0, average: null, paid: 0 });
  const k = kpis(orders);
  assert.equal(k.orders, 5);
  assert.equal(k.paid, 3);
  assert.equal(k.revenue, 60000);
  assert.equal(k.average, 20000);
});

test('delta: pas de division par zéro, arrondi à 0,1 %', () => {
  assert.equal(delta(5, 0), null);
  assert.equal(delta(150, 100), 50);
  assert.equal(delta(1, 3), -66.7);
  assert.equal(formatDelta(null), '—');
  assert.equal(formatDelta(12.5), '+12,5 %');
  assert.equal(formatDelta(-3), '−3 %');
  assert.equal(formatDelta(0), '0 %');
});

test('splitPeriods: deux fenêtres adjacentes sans recouvrement ni perte', () => {
  const { current, previous } = splitPeriods(orders, 24, NOW);
  assert.deepEqual(current.map((x) => x.id).sort(), [1, 2, 3, 4, 5]);
  assert.equal(previous.length, 0);
  const s = splitPeriods(orders, 6, NOW);
  assert.deepEqual(s.current.map((x) => x.id).sort(), [1, 2, 3, 4]);
  assert.equal(s.previous.length, 0); // la commande du 03/11 20 h date de plus de 12 h
});

test('répartition par statut: décroissante puis alphabétique', () => {
  const d = statusDistribution([...orders, o(6, 'PAID', 1, '2026-11-04T11:11:00Z')]);
  assert.deepEqual(d[0], { status: 'PAID', count: 2 });
  assert.equal(d.reduce((n, x) => n + x.count, 0), 6);
});

test('entonnoir: une commande livrée a traversé toutes les étapes, taux relatifs aux créées', () => {
  const f = funnel(orders);
  assert.deepEqual(f.map((x) => x.count), [5, 3, 2, 2, 1]);
  assert.equal(f[1].rate, 60);
  assert.equal(funnel([])[0].rate, null);
});

test('carte de chaleur: jour et heure en Europe/Paris', () => {
  const h = heatmap([o(1, 'PAID', 1, '2026-11-04T11:10:00Z'), o(2, 'PAID', 1, '2026-11-04T11:50:00Z')]); // mercredi 04/11/2026, 12 h à Paris (UTC+1)
  assert.equal(h.cells[2][12], 2);
  assert.equal(h.max, 2);
  assert.equal(h.rows.length, 7);
  assert.equal(h.cols.length, 24);
});
