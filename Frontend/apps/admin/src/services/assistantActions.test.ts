/** Table fermée des actions d'interface de l'assistant : routes connues, paramètres revalidés, bornes de période Europe/Paris. Fonctions pures, sans réseau. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { periodBounds, resolveAction, type UiAction } from './assistantActions.ts';

const act = (route_id: string, params?: Record<string, unknown>, type = 'navigate'): UiAction => ({ action_id: 'a1', type, route_id, params, state: 'authorized' });
const ID = '3f2a9c1d-1111-4222-8333-444455556666';

test('une route connue avec des paramètres valides devient une destination locale', () => {
  const r = resolveAction(act('orders_list', { status: 'PAYMENT_FAILED', period: 'today' }, 'apply_filters'));
  assert.ok(r.ok);
  assert.deepEqual(r.dest, { pathname: '/orders', params: { status: 'PAYMENT_FAILED', period: 'today' } });
  const d = resolveAction(act('repair_detail', { repair_id: ID.toUpperCase() }, 'open_detail'));
  assert.ok(d.ok);
  assert.deepEqual(d.dest, { pathname: '/repairs', params: { open: ID } });
  const b = resolveAction(act('procurement_draft', { proposal_id: ID }, 'open_detail'));
  assert.ok(b.ok && b.dest.params.draft === ID);
});

test('les pages Alertes et Livraisons du back-office sont des destinations connues, sans paramètre', () => {
  const a = resolveAction(act('alerts'));
  assert.ok(a.ok && a.dest.pathname === '/alerts');
  const d = resolveAction(act('deliveries'));
  assert.ok(d.ok && d.dest.pathname === '/deliveries');
  assert.equal(resolveAction(act('alerts', { owner: 'u2' })).ok, false);
});

test('un identifiant de route inconnu ou une URL est refusé : jamais de navigation libre', () => {
  for (const id of ['admin_secret', 'https://evil.example', '/orders', 'javascript:alert(1)', '']) assert.equal(resolveAction(act(id)).ok, false, id);
});

test('les paramètres hors liste ou hors valeurs sont refusés (revalidation côté interface)', () => {
  assert.equal(resolveAction(act('orders_list', { status: 'DROP' })).ok, false);
  assert.equal(resolveAction(act('orders_list', { owner: 'u2' })).ok, false);
  assert.equal(resolveAction(act('orders_list', { period: '2026-01-01' })).ok, false);
  assert.equal(resolveAction(act('repair_detail', { repair_id: 'R-024' }, 'open_detail')).ok, false);
  assert.equal(resolveAction(act('repair_detail', {}, 'open_detail')).ok, false);
  assert.equal(resolveAction(act('procurement', { budget_eur: -1 })).ok, false);
  assert.equal(resolveAction(act('procurement', { budget_eur: 1e9 })).ok, false);
  assert.equal(resolveAction(act('procurement', { budget_eur: '500' })).ok, false);
});

test('le budget accepté est transmis comme préremplissage, rien n\'est calculé ni validé', () => {
  const r = resolveAction(act('procurement', { budget_eur: 2500 }, 'prefill_draft'));
  assert.ok(r.ok);
  assert.deepEqual(r.dest, { pathname: '/procurement', params: { budget: '2500' } });
});

test('période « aujourd\'hui » : jour civil Europe/Paris en UTC (heure d\'hiver)', () => {
  const b = periodBounds('today', new Date('2026-11-06T22:30:00Z')); // 23 h 30 à Paris
  assert.deepEqual(b, { from: '2026-11-05T23:00:00Z', to: '2026-11-06T23:00:00Z' });
});

test('période « aujourd\'hui » : heure d\'été (UTC+2)', () => {
  const b = periodBounds('today', new Date('2026-07-14T10:00:00Z'));
  assert.deepEqual(b, { from: '2026-07-13T22:00:00Z', to: '2026-07-14T22:00:00Z' });
});

test('hier, 7 jours et 30 jours', () => {
  const now = new Date('2026-11-06T22:30:00Z');
  assert.equal(periodBounds('yesterday', now).from, '2026-11-04T23:00:00Z');
  assert.equal(periodBounds('7d', now).from, '2026-10-30T23:00:00Z');
  assert.equal(periodBounds('30d', now).to, '2026-11-06T23:00:00Z');
});

test('le passage à l\'heure d\'hiver (dernier dimanche d\'octobre) ne décale pas les bornes', () => {
  const b = periodBounds('today', new Date('2026-10-25T12:00:00Z')); // jour de 25 h
  assert.deepEqual(b, { from: '2026-10-24T22:00:00Z', to: '2026-10-25T23:00:00Z' });
});

// ---- confirmation APRÈS exécution : l'adresse réellement atteinte doit correspondre à l'action ----------------------------------------------
import { expectedUrl, matchesLocation, ORDER_STATUSES } from './assistantActions.ts';

test("l'adresse attendue d'une action reprend le chemin et tous les filtres validés", () => {
  const r = resolveAction(act('orders_list', { status: 'PAYMENT_FAILED', period: 'today' }, 'apply_filters'));
  assert.ok(r.ok);
  assert.equal(expectedUrl(r.dest), '/orders?status=PAYMENT_FAILED&period=today');
  assert.equal(expectedUrl({ pathname: '/orders', params: {} }), '/orders');
});

test("matchesLocation : même chemin et TOUS les paramètres attendus avec leur valeur exacte, sinon l'exécution n'est pas confirmée", () => {
  const d = { pathname: '/orders', params: { status: 'PAYMENT_FAILED', period: 'today' } };
  assert.equal(matchesLocation(d, '/orders', '?status=PAYMENT_FAILED&period=today'), true);
  assert.equal(matchesLocation(d, '/orders', '?period=today&status=PAYMENT_FAILED&page=2'), true);   // des paramètres en plus n'empêchent pas la confirmation
  assert.equal(matchesLocation(d, '/orders/', '?status=PAYMENT_FAILED&period=today'), true);          // barre finale tolérée
  assert.equal(matchesLocation(d, '/orders', '?status=PAYMENT_FAILED'), false);                       // filtre manquant
  assert.equal(matchesLocation(d, '/orders', '?status=PAID&period=today'), false);                    // autre valeur
  assert.equal(matchesLocation(d, '/repairs', '?status=PAYMENT_FAILED&period=today'), false);         // autre page
  assert.equal(matchesLocation({ pathname: '/repairs', params: { open: ID } }, '/repairs', `?open=${ID}`), true);
});

test('les statuts de commande proposés sont ceux que la page Commandes sait filtrer, y compris le paiement en attente', () => {
  assert.deepEqual([...ORDER_STATUSES].sort(), ['CANCELLED', 'DELIVERED', 'PAID', 'PAYMENT_FAILED', 'PAYMENT_PENDING', 'PENDING', 'PREPARING', 'SHIPPED']);
  assert.equal(resolveAction(act('orders_list', { status: 'PAYMENT_PENDING' }, 'apply_filters')).ok, true);
  assert.equal(resolveAction(act('orders_list', { status: 'STOCK_RESERVED' }, 'apply_filters')).ok, false);   // statut que la page n'applique pas : refusé, jamais ignoré
});

test("la liste des réparations n'accepte plus qu'un filtre de statut (la page n'applique pas de catégorie)", () => {
  assert.equal(resolveAction(act('repairs_list', { status: 'NO_MATCH' }, 'apply_filters')).ok, true);
  assert.equal(resolveAction(act('repairs_list', { category: 'PUMP' }, 'apply_filters')).ok, false);
});

test('la route des rapports n\'accepte aucun paramètre', () => {
  const ok = resolveAction(act('reports'));
  assert.ok(ok.ok);
  assert.deepEqual(ok.dest, { pathname: '/reports', params: {} });
  assert.equal(resolveAction(act('reports', { report_id: ID })).ok, false);
});

test('la route des réceptions accepte un identifiant de lot valide et refuse le reste', () => {
  const r = resolveAction(act('receipts', { batch_id: ID.toUpperCase() }, 'open_detail'));
  assert.ok(r.ok);
  assert.deepEqual(r.dest, { pathname: '/receipts', params: { batch: ID } });
  assert.equal(resolveAction(act('receipts', { batch_id: 'pas-un-uuid' })).ok, false);
  assert.equal(resolveAction(act('receipts', { warehouse: 3 })).ok, false);
  assert.deepEqual(resolveAction(act('receipts')).ok && resolveAction(act('receipts')).dest, { pathname: '/receipts', params: {} });
});
