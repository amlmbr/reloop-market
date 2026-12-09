/** Règles du formulaire de demande de réparation et contrastes de la palette jade : fonctions pures, sans réseau ni React. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { MAX_EXTRA, buildPayload, categoryCount, contrastRatio, emptyDraft, fieldFromServerError, parseBudget, selectMain, toggleExtra, validate, type Draft } from './repairsRules.ts';
import { jadePairs } from '../components/repairs/theme.ts';

const draft = (p: Partial<Draft> = {}): Draft => ({ ...emptyDraft('Barista Duo'), symptom: 'Fuite au joint', ...p });

test('une pièce complémentaire exige une pièce principale', () => {
  assert.equal(toggleExtra(draft(), 'SENSOR').refused, "Choisissez d'abord la pièce principale.");
  assert.deepEqual(toggleExtra(draft({ category: 'PUMP' }), 'SENSOR').extra, ['SENSOR']);
  const p = validate(draft({ category: null, extra: ['SENSOR'] }));
  assert.ok(p.some((x) => x.field === 'extra' && x.step === 2));
});

test('au plus trois complémentaires, sans doublon, différentes de la principale', () => {
  let d = draft({ category: 'PUMP' });
  for (const c of ['SENSOR', 'MOTOR', 'ACCESSORY'] as const) d = { ...d, extra: toggleExtra(d, c).extra };
  assert.equal(d.extra.length, MAX_EXTRA);
  assert.ok(toggleExtra(d, 'ELECTRONIC_BOARD').refused?.includes('Trois'));        // quatrième refusée
  assert.deepEqual(toggleExtra(d, 'MOTOR').extra, ['SENSOR', 'ACCESSORY']);         // un second appui retire
  assert.ok(toggleExtra(d, 'PUMP').refused);                                         // la principale n'est pas proposable
  assert.ok(validate({ ...d, extra: ['SENSOR', 'SENSOR'] }).length > 0);              // doublon
  assert.ok(validate({ ...d, extra: ['PUMP'] }).length > 0);                          // égale à la principale
  assert.ok(validate({ ...d, extra: ['SENSOR', 'MOTOR', 'ACCESSORY', 'ELECTRONIC_BOARD'] }).length > 0);
});

test('changer la principale retire la complémentaire devenue principale ; « Peu importe » efface les complémentaires', () => {
  const d = draft({ category: 'PUMP', extra: ['SENSOR', 'MOTOR'] });
  assert.deepEqual(selectMain(d, 'SENSOR'), { category: 'SENSOR', extra: ['MOTOR'] });
  assert.deepEqual(selectMain(d, null), { category: null, extra: [] });
});

test('le compteur annonce principale + complémentaires', () => {
  assert.equal(categoryCount({ category: 'PUMP', extra: ['SENSOR', 'ELECTRONIC_BOARD'] }), 3);
  assert.equal(categoryCount({ category: null, extra: [] }), 0);
});

test('validation par étape : modèle, puis pièces, puis description et budget', () => {
  assert.deepEqual(validate(emptyDraft(), 1).map((p) => p.field), ['model']);
  assert.equal(validate(draft({ category: 'PUMP' }), 2).length, 0);
  assert.deepEqual(validate(draft({ symptom: '   ' })).map((p) => p.field), ['symptom']);
  assert.deepEqual(validate(draft({ budget: '-3' })).map((p) => p.field), ['budget']);
  assert.deepEqual(validate(draft({ budget: '2 000000' })).map((p) => p.field), ['budget']);   // au-delà du plafond serveur
  assert.deepEqual(validate(draft({ budget: '' })), []);                                        // budget facultatif
});

test('budget : virgule décimale, centimes entiers', () => {
  assert.deepEqual(parseBudget('12,50'), { ok: true, cents: 1250 });
  assert.deepEqual(parseBudget(''), { ok: true, cents: null });
  assert.deepEqual(parseBudget('abc'), { ok: false });
  assert.deepEqual(parseBudget('0'), { ok: false });
});

test('la charge utile reprend le flux existant et n’envoie les complémentaires qu’avec une principale', () => {
  const p = buildPayload(draft({ category: 'PUMP', extra: ['SENSOR'], budget: '500', serial: ' SN-1 ' }));
  assert.deepEqual(p, { equipment_model: 'Barista Duo', equipment_serial: 'SN-1', category: 'PUMP', additional_categories: ['SENSOR'], symptom: 'Fuite au joint', budget_cents: 50000 });
  const simple = buildPayload(draft());
  assert.equal(simple.category, undefined);
  assert.equal(simple.additional_categories, undefined);
  assert.equal(simple.budget_cents, undefined);
});

test('un refus du serveur ramène à l’étape et au champ concernés', () => {
  const f = (m: string) => fieldFromServerError(422, 'VALIDATION_ERROR', m);
  assert.deepEqual(f('body: Value error, des pièces complémentaires exigent une catégorie principale')?.field, 'extra');
  assert.equal(f('body: Value error, des pièces complémentaires exigent une catégorie principale')?.step, 2);
  assert.equal(f('body.additional_categories: List should have at most 3 items')?.field, 'extra');
  assert.equal(f('body.category: Input should be PUMP')?.field, 'category');
  assert.equal(f('body.symptom: String should have at least 1 character')?.step, 3);
  assert.equal(f('body.budget_cents: Input should be greater than 0')?.field, 'budget');
  assert.equal(f('body.equipment_model: String should have at least 1 character')?.step, 1);
  assert.equal(f('quelque chose d’inattendu'), null);
  assert.equal(fieldFromServerError(503, 'UPSTREAM_UNAVAILABLE', 'body.symptom'), null);
});

test('la palette jade respecte les contrastes WCAG AA visés', () => {
  for (const p of jadePairs) assert.ok(contrastRatio(p.fg, p.bg) >= p.min, `${p.name} : ${contrastRatio(p.fg, p.bg).toFixed(2)} < ${p.min}`);
});
