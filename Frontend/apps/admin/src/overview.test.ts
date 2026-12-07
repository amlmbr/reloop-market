/** Logique pure de la vue d'ensemble : période, dossiers récents, « À traiter » avec liens filtrés, et distinction zéro / période sans données / indisponible. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { classifyBlock, inWindow, parseWindow, periodText, periodWindow, recentRepairs, repairCounts, shortId, todoItems, windowIso, type RepairLite } from './overview.ts';
import { kpis, splitPeriods } from './analytics.ts';

const NOW = Date.parse('2026-11-07T12:00:00Z');
const day = (n: number) => new Date(NOW - n * 86400_000).toISOString();
const rep = (id: string, status: string, daysAgo: number): RepairLite => ({ id, status, equipment_model: 'Barista Duo', created_at: day(daysAgo + 1), updated_at: day(daysAgo) });

test('classement des blocs : zéro, période sans données, indisponible et droit absent ne se confondent jamais', () => {
  const base = { allowed: true, loading: false, error: false };
  assert.equal(classifyBlock({ ...base, sourceCount: 12, value: 0 }), 'zero');                 // la source répond, la grandeur vaut vraiment 0
  assert.equal(classifyBlock({ ...base, sourceCount: 0, value: 0 }), 'empty-period');          // la période ne contient aucune donnée
  assert.equal(classifyBlock({ ...base, error: true, sourceCount: null, value: null }), 'unavailable');
  assert.equal(classifyBlock({ ...base, error: true, sourceCount: 5, value: 5 }), 'unavailable');   // une erreur l'emporte : jamais un ancien chiffre présenté comme sûr
  assert.equal(classifyBlock({ ...base, allowed: false, sourceCount: null, value: null }), 'denied');
  assert.equal(classifyBlock({ ...base, loading: true, sourceCount: null, value: null }), 'loading');
  assert.equal(classifyBlock({ ...base, sourceCount: 3, value: 3 }), 'data');
});

test('la période est une fenêtre glissante et s’écrit avec ses bornes', () => {
  const w = periodWindow(168, NOW);
  assert.equal(w.to - w.from, 168 * 3600_000);
  assert.match(periodText(168, NOW), /^du 31\/10\/2026 au 07\/11\/2026$/);
});

test('comptes de dossiers : ouverts = soumis + proposés + sans correspondance + acceptés', () => {
  const c = repairCounts([rep('a', 'MATCHED', 1), rep('b', 'NO_MATCH', 2), rep('c', 'COMPLETED', 3), rep('d', 'ACCEPTED', 4), rep('e', 'CANCELLED', 5)]);
  assert.equal(c.open, 3);
  assert.equal(c.byStatus.COMPLETED, 1);
  assert.equal(repairCounts([]).open, 0);
});

test('dossiers récents : filtrés par la période, du plus récent au plus ancien, bornés', () => {
  const items = [rep('old', 'MATCHED', 20), rep('mid', 'MATCHED', 5), rep('new', 'NO_MATCH', 2)];
  assert.deepEqual(recentRepairs(items, 168, NOW).map((r) => r.id), ['new', 'mid']);
  assert.deepEqual(recentRepairs(items, 24 * 30, NOW).map((r) => r.id), ['new', 'mid', 'old']);
  assert.deepEqual(recentRepairs(items, 24, NOW), []);                                          // période sans données
  assert.equal(recentRepairs(items, 24 * 30, NOW, 2).length, 2);
  assert.equal(shortId('0a1b2c3d-1111-4222-8333-444455556666'), '#0A1B2C3D');
});

test('« À traiter » : chaque alerte porte le lien de sa vue filtrée', () => {
  const t = todoItems({
    hours: 168, now: NOW,
    stock: { state: 'ok', value: { low: 4, zero: 1 } }, repairs: { state: 'ok', value: { byStatus: { MATCHED: 2, NO_MATCH: 1, SUBMITTED: 0 } } },
    payments: { state: 'ok', value: { failed: 3 } }, saturated: { state: 'ok', value: { names: ['Entrepôt Nord'] } },
  });
  const href = Object.fromEntries(t.items.map((i) => [i.id, i.href]));
  assert.deepEqual(href.payments, { pathname: '/orders', params: { status: 'PAYMENT_FAILED', ...windowIso(168, NOW) } });   // bornes EXACTES de la fenêtre affichée, pas des jours civils
  assert.deepEqual(href.stock, { pathname: '/logistics', params: { section: 'stock', low: '1' } });
  assert.deepEqual(href.matched, { pathname: '/repairs', params: { status: 'MATCHED' } });
  assert.deepEqual(href['no-match'], { pathname: '/repairs', params: { status: 'NO_MATCH' } });
  assert.equal(href.submitted, undefined);                                                     // 0 dossier à relancer : pas de ligne
  assert.equal(t.items.find((i) => i.id === 'stock')?.tone, 'danger');                         // une rupture rend l'alerte critique
  assert.equal(t.unavailable.length, 0);
});

test('« À traiter » : une source indisponible n’est JAMAIS lue comme « rien à traiter »', () => {
  const t = todoItems({
    hours: 24, now: NOW,
    stock: { state: 'unavailable', why: 'service injoignable' }, repairs: { state: 'denied' },
    payments: { state: 'ok', value: { failed: 0 } }, saturated: { state: 'loading' },
  });
  assert.equal(t.items.length, 0);
  assert.deepEqual(t.unavailable.map((u) => u.id), ['stock']);                                  // signalée à part ; l'écran ne dira pas « tout va bien »
  const p = todoItems({ hours: 24, now: NOW, stock: { state: 'denied' }, repairs: { state: 'denied' }, payments: { state: 'ok', value: { failed: 1 } }, saturated: { state: 'denied' } });
  assert.deepEqual(p.items[0].href.params, { status: 'PAYMENT_FAILED', from: '2026-11-06T12:00:00.000Z', to: '2026-11-07T12:00:00.000Z' });
});

test('fenêtre demi-ouverte : une commande exactement à la borne basse est comptée, exactement à la borne haute elle ne l\'est pas', () => {
  const w = periodWindow(24, NOW);
  assert.equal(inWindow(w.from, w), true);          // borne basse incluse
  assert.equal(inWindow(w.from - 1, w), false);     // une milliseconde avant : exclue
  assert.equal(inWindow(w.to - 1, w), true);
  assert.equal(inWindow(w.to, w), false);           // borne haute exclue (comme `created_at < to` côté API)
  const iso = windowIso(24, NOW);
  assert.deepEqual(iso, { from: '2026-11-06T12:00:00.000Z', to: '2026-11-07T12:00:00.000Z' });
  assert.equal(Date.parse(iso.to) - Date.parse(iso.from), 24 * 3600_000);
});

test('le compte du tableau de bord et celui de la page Commandes (mêmes bornes, même règle) ne divergent jamais, y compris aux bornes', () => {
  const at = (ms: number, id: number) => ({ id, status: 'PAID', total_cents: 100, created_at: new Date(ms).toISOString() });
  const w = periodWindow(24, NOW);
  const orders = [at(w.from - 1, 1), at(w.from, 2), at(w.from + 1, 3), at(w.to - 1, 4), at(w.to, 5)];
  const dashboard = splitPeriods(orders, 24, NOW).current.map((o) => o.id);
  const sqlLike = orders.filter((o) => { const t = Date.parse(o.created_at); return t >= Date.parse(windowIso(24, NOW).from) && t < Date.parse(windowIso(24, NOW).to); }).map((o) => o.id);
  assert.deepEqual(dashboard, [2, 3, 4]);
  assert.deepEqual(dashboard, sqlLike);
  assert.equal(kpis(splitPeriods(orders, 24, NOW).current).orders, 3);
  assert.deepEqual(splitPeriods(orders, 24, NOW).previous.map((o) => o.id), [1]);   // l'ordre juste avant la borne basse tombe dans la période PRÉCÉDENTE
});

test('lien profond ?from=&to= : seules des bornes ISO UTC valides, ordonnées et de 62 jours au plus sont appliquées', () => {
  assert.deepEqual(parseWindow('2026-11-06T12:00:00.000Z', '2026-11-07T12:00:00.000Z'), { from: '2026-11-06T12:00:00.000Z', to: '2026-11-07T12:00:00.000Z' });
  assert.equal(parseWindow('2026-11-06T12:00:00Z', '2026-11-06T12:00:00Z'), undefined);          // fin = début : refusée
  assert.equal(parseWindow('2026-11-07T12:00:00Z', '2026-11-06T12:00:00Z'), undefined);          // fin avant le début
  assert.equal(parseWindow('hier', 'demain'), undefined);                                  // pas une date ISO
  assert.equal(parseWindow('2026-11-06T12:00:00+01:00', '2026-11-07T12:00:00Z'), undefined);     // décalage non UTC refusé
  assert.equal(parseWindow('2026-01-01T00:00:00Z', '2026-11-07T00:00:00Z'), undefined);          // plus de 62 jours
  assert.equal(parseWindow(undefined, '2026-11-07T12:00:00Z'), undefined);
});
