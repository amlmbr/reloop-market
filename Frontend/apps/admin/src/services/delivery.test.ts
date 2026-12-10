/** Règles d'affichage de la livraison : une action n'est proposée que dans l'état où le serveur l'accepte. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { courierActions, DELIVERY_LABEL, DELIVERY_STATES, logisticsActions } from './delivery.ts';

test('« prête » seulement pour une commande en préparation', () => {
  assert.equal(logisticsActions({ status: 'TICKET_ISSUED', attempts: 0, order_status: 'PREPARING' }).ready, true);
  assert.equal(logisticsActions({ status: 'TICKET_ISSUED', attempts: 0, order_status: 'PAID' }).ready, false);
});

test('affecter exige READY ; réaffecter et retirer exigent ASSIGNED', () => {
  const r = logisticsActions({ status: 'READY', attempts: 0, order_status: 'PREPARING' });
  assert.deepEqual([r.assign, r.reassign, r.unassign], [true, false, false]);
  const a = logisticsActions({ status: 'ASSIGNED', attempts: 0, order_status: 'PREPARING' });
  assert.deepEqual([a.assign, a.reassign, a.unassign], [false, true, true]);
});

test('le retour se lance après un échec ou une prise en charge, et se réceptionne en cours de retour', () => {
  assert.equal(logisticsActions({ status: 'FAILED_ATTEMPT', attempts: 1, order_status: 'SHIPPED' }).startReturn, true);
  assert.equal(logisticsActions({ status: 'DELIVERED', attempts: 0, order_status: 'DELIVERED' }).startReturn, false);
  assert.equal(logisticsActions({ status: 'RETURNING', attempts: 3, order_status: 'SHIPPED' }).receiveReturn, true);
});

test('le livreur suit sa mission pas à pas', () => {
  const a = courierActions({ status: 'ASSIGNED', attempts: 0 });
  assert.deepEqual([a.pickup, a.start, a.confirm], [true, false, false]);
  assert.equal(courierActions({ status: 'PICKED_UP', attempts: 0 }).start, true);
  const d = courierActions({ status: 'IN_DELIVERY', attempts: 0 });
  assert.deepEqual([d.confirm, d.incident], [true, true]);
});

test('après trois échecs, plus de nouvelle tentative : la logistique décide du retour', () => {
  assert.equal(courierActions({ status: 'FAILED_ATTEMPT', attempts: 2 }).start, true);
  const b = courierActions({ status: 'FAILED_ATTEMPT', attempts: 3 });
  assert.deepEqual([b.start, b.retryBlocked], [false, true]);
});

test('chaque état connu a un libellé', () => {
  assert.equal(DELIVERY_STATES.length, 10);
  for (const s of DELIVERY_STATES) assert.ok(DELIVERY_LABEL[s].length > 2);
});
