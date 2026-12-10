/** Sous-titres WebVTT : analyse du fichier réel du film d'accueil et repère de la ligne active. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { activeCue, parseTimestamp, parseVtt } from './captions.ts';

test('horodatages : heures facultatives, millisecondes obligatoires, le reste est refusé', () => {
  assert.equal(parseTimestamp('00:00:03.400'), 3.4);
  assert.equal(parseTimestamp('01:02.500'), 62.5);
  assert.equal(parseTimestamp('01:00:00.000'), 3600);
  for (const bad of ['3.4', '00:00:03', 'abc', '']) assert.ok(Number.isNaN(parseTimestamp(bad)), bad);
});

test('analyse : en-tête et NOTE ignorés, lignes d\'un bloc jointes, blocs invalides écartés', () => {
  const vtt = 'WEBVTT\nLanguage: fr\n\nNOTE\nun commentaire --> pas une ligne\n\n00:00:00.000 --> 00:00:02.000\nPremière ligne.\nSuite.\n\n00:00:05.000 --> 00:00:04.000\nFin avant début\n\n00:00:02.500 --> 00:00:04.000 align:center\n<i>Seconde</i>\n';
  assert.deepEqual(parseVtt(vtt), [{ start: 0, end: 2, text: 'Première ligne. Suite.' }, { start: 2.5, end: 4, text: 'Seconde' }]);
});

test('ligne active : intervalle demi-ouvert, null entre deux lignes', () => {
  const cues = parseVtt('WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nA\n\n00:00:03.000 --> 00:00:04.000\nB\n');
  assert.equal(activeCue(cues, 0)?.text, 'A');
  assert.equal(activeCue(cues, 1.99)?.text, 'A');
  assert.equal(activeCue(cues, 2), null);
  assert.equal(activeCue(cues, 3.5)?.text, 'B');
  assert.equal(activeCue(cues, 4), null);
});

test('le fichier réel du film : au moins 7 lignes, la première démarre au début, la dernière finit avant la durée du film (30,69 s)', () => {
  const cues = parseVtt(readFileSync(new URL('../../public/media/reloop-market-accueil.fr.vtt', import.meta.url), 'utf8'));
  assert.ok(cues.length >= 7);
  assert.ok(cues[0].start < 0.5);
  assert.ok(cues[cues.length - 1].end < 30.69);
  assert.ok(cues.map((c) => c.text).join(' ').includes('Découvrez les pièces disponibles'));
});
