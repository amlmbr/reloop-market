// Tests de la table fermée des actions de l'assistant client (fonctions pures) : aucune route interne, aucun paramètre libre, aucune URL.
import test from 'node:test';
import assert from 'node:assert/strict';
import { expectedUrl, matchesLocation, resolveAction } from './assistantActions.ts';

const act = (route_id: string, params?: Record<string, unknown>) => ({ action_id: 'a1', type: 'navigate', route_id, params, state: 'authorized' });

test('les routes simples se traduisent en pages de la boutique', () => {
  for (const [id, path] of [['shop_home', '/'], ['shop_cart', '/cart'], ['shop_orders', '/orders'], ['shop_repairs', '/repairs'], ['shop_help', '/help']] as const) {
    const r = resolveAction(act(id));
    assert.ok(r.ok && r.dest.pathname === path);
  }
});

test('une route interne ou inconnue est refusée : l\'interface n\'exécute jamais ce qu\'elle ne sait pas expliquer', () => {
  for (const id of ['overview', 'orders_list', 'observability', 'procurement', 'repair_detail', 'javascript:alert(1)', 'https://exemple.test', '../admin']) {
    assert.equal(resolveAction(act(id)).ok, false, id);
  }
});

test('fiche produit : entier strict, quantité 1 à 99, aucun autre paramètre', () => {
  const ok = resolveAction(act('shop_product', { product_id: 1021, qty: 2 }));
  assert.ok(ok.ok && ok.dest.pathname === '/product/1021' && ok.dest.params.qty === '2');
  for (const bad of [{ product_id: '10; DROP' }, { product_id: -1 }, { product_id: 1, qty: 0 }, { product_id: 1, qty: 100 }, { product_id: 1, customer_id: 9 }, {}]) {
    assert.equal(resolveAction(act('shop_product', bad)).ok, false, JSON.stringify(bad));
  }
});

test('commande et dossier : identifiants typés, jamais de chemin libre', () => {
  assert.ok(resolveAction(act('shop_order_detail', { order_id: 12 })).ok);
  assert.equal(resolveAction(act('shop_order_detail', { order_id: '12/../../x' })).ok, false);
  assert.ok(resolveAction(act('shop_repair_detail', { repair_id: '1A2B3C4D-1111-2222-3333-444455556666' })).ok);
  assert.equal(resolveAction(act('shop_repair_detail', { repair_id: 'pas-un-uuid' })).ok, false);
});

test('catalogue : filtres de listes fermées seulement', () => {
  const r = resolveAction(act('shop_catalog', { q: 'pompe', sector: 'AERONAUTICS', category: 'PUMP' }));
  assert.ok(r.ok && r.dest.params.sector === 'AERONAUTICS');
  assert.equal(resolveAction(act('shop_catalog', { sector: 'MILITARY' })).ok, false);
  assert.equal(resolveAction(act('shop_catalog', { evil: 1 })).ok, false);
});

test('demande de réparation préremplie : champs bornés, marquée « new », jamais envoyée', () => {
  const r = resolveAction(act('shop_repair_new', { equipment_model: 'Machine X100', symptom: 'fuite', category: 'PUMP', budget_eur: 300 }));
  assert.ok(r.ok && r.dest.pathname === '/repairs' && r.dest.params.new === '1' && r.dest.params.budget === '300');
  assert.equal(resolveAction(act('shop_repair_new', { budget_eur: -5 })).ok, false);
});

test('la destination constatée doit correspondre à la destination attendue', () => {
  const r = resolveAction(act('shop_product', { product_id: 5, qty: 3 }));
  assert.ok(r.ok);
  if (r.ok) {
    assert.equal(expectedUrl(r.dest), '/product/5?qty=3');
    assert.ok(matchesLocation(r.dest, '/product/5/', '?qty=3'));
    assert.ok(!matchesLocation(r.dest, '/product/6', '?qty=3'));
  }
});
