/** Centre d'alertes : libellés, fraîcheur et liens de l'écran (fonctions pures). */
import assert from 'node:assert/strict';
import test from 'node:test';
import { EVENT_LABEL, HANDLING_LABEL, HANDLING_STATES, SEVERITY_LABEL, TYPES, TYPE_LABEL, deferOptions, freshness, relatedRoute } from './alerts.ts';

test('chaque type, traitement et sévérité a un libellé français', () => {
  for (const t of TYPES) assert.ok(TYPE_LABEL[t].length > 3, t);
  for (const h of HANDLING_STATES) assert.ok(HANDLING_LABEL[h].length > 3, h);
  assert.deepEqual(Object.keys(SEVERITY_LABEL), ['INFO', 'WARNING', 'CRITICAL']);
  for (const k of ['OPENED', 'RESOLVED', 'ACKNOWLEDGED', 'ASSIGNED', 'COMMENTED', 'DEFERRED', 'DISMISSED', 'REMINDER']) assert.ok(EVENT_LABEL[k], k);
});

test('fraîcheur : à l\'instant, minutes, heures, jours ; date absente ou invalide dite sans inventer', () => {
  const now = Date.parse('2026-12-10T12:00:00Z');
  assert.equal(freshness('2026-12-10T11:59:40Z', now), "à l'instant");
  assert.equal(freshness('2026-12-10T11:55:00Z', now), 'il y a 5 min');
  assert.equal(freshness('2026-12-10T09:00:00Z', now), 'il y a 3 h');
  assert.equal(freshness('2026-12-07T12:00:00Z', now), 'il y a 3 j');
  assert.equal(freshness(null, now), 'jamais');
  assert.equal(freshness('pas une date', now), 'date inconnue');
});

test('le lien suit l\'objet concerné et n\'est jamais inventé', () => {
  assert.equal(relatedRoute({ kind: 'stock', product_id: 1, warehouse_id: 3 })?.href, '/logistics');
  assert.equal(relatedRoute({ kind: 'orders' })?.href, '/orders');
  assert.equal(relatedRoute(null), null);
  assert.equal(relatedRoute({ kind: 'inconnu' }), null);
});

test('les reports proposés tiennent dans la limite de 7 jours du serveur', () => {
  assert.ok(deferOptions().every((o) => o.hours > 0 && o.hours <= 24 * 7));
});
