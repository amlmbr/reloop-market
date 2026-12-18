/** Calculs de la carte de suivi. */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { demoRoute, distanceKm, fitZoom, project } from '../../../../packages/ui/src/map-math.ts';

const lyon = { latitude: 45.7578, longitude: 4.832 };
const paris = { latitude: 48.8566, longitude: 2.3522 };

test('projection : le centre du monde est au milieu', () => {
  assert.deepEqual(project({ latitude: 0, longitude: 0 }, 0), { x: 128, y: 128 });
});

test('distance Lyon – Paris à vol d\'oiseau, et zoom qui contient les deux points', () => {
  assert.ok(Math.abs(distanceKm(lyon, paris) - 392) < 5);
  const z = fitZoom([lyon, paris], 640, 280);
  const [a, b] = [project(lyon, z), project(paris, z)];
  assert.ok(Math.abs(a.x - b.x) <= 640 - 96 && Math.abs(a.y - b.y) <= 280 - 96);
});

test('le trajet de démonstration se rapproche et finit à la destination', () => {
  const route = demoRoute(lyon, 10);
  assert.equal(route.length, 10);
  assert.ok(distanceKm(route[0], lyon) > distanceKm(route[5], lyon));
  assert.ok(distanceKm(route[9], lyon) < 0.001);
});
