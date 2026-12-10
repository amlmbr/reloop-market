/** Rapport hebdomadaire du chiffre d'affaires : montants, pourcentages et semaines proposées (fonctions pures). */
import assert from 'node:assert/strict';
import test from 'node:test';
import { addDays, barHeights, euros, finishedWeeks, frDate, isFinishedWeek, mondayOf, parisDate, percent, reportFileName } from './weeklyRevenue.ts';

test('les montants sont en euros à la française et ne mentent jamais sur une valeur inconnue', () => {
  assert.equal(euros(1234567), '12 345,67 €');
  assert.equal(euros(5), '0,05 €');
  assert.equal(euros(0), '0,00 €');
  assert.equal(euros(-150), '-1,50 €');
  assert.equal(euros(100000000), '1 000 000,00 €');
  assert.equal(euros(null), 'n/a');
  assert.equal(euros(undefined), 'n/a');
});

test('un pourcentage indéfini n\'est jamais affiché comme zéro', () => {
  assert.equal(percent(23.47), '+23,47 %');
  assert.equal(percent(-100), '-100,00 %');
  assert.equal(percent(0), '0,00 %');
  assert.equal(percent(null), 'non défini');
});

test('le lundi d\'une date et l\'arithmétique de dates ignorent l\'heure d\'été', () => {
  assert.equal(mondayOf('2026-12-10'), '2026-12-07');
  assert.equal(mondayOf('2026-12-07'), '2026-12-07');
  assert.equal(mondayOf('2026-12-13'), '2026-12-07');
  assert.equal(addDays('2026-03-23', 7), '2026-03-30');                        // semaine de 167 h : toujours 7 dates
  assert.equal(addDays('2026-10-19', 7), '2026-10-26');
  assert.equal(frDate('2026-11-23'), '23/11/2026');
});

test('la date locale de Paris diffère de la date UTC autour de minuit', () => {
  assert.equal(parisDate(new Date('2026-12-13T23:30:00Z')), '2026-12-14');     // 00:30 à Paris : lundi
  assert.equal(parisDate(new Date('2026-12-13T22:59:00Z')), '2026-12-13');     // 23:59 à Paris : encore dimanche
  assert.equal(parisDate(new Date('2026-07-01T22:30:00Z')), '2026-07-02');     // été : UTC+2
});

test('une semaine n\'est terminée qu\'à partir du lundi suivant 00:00 heure de Paris', () => {
  assert.equal(isFinishedWeek('2026-12-07', new Date('2026-12-13T22:59:00Z')), false);
  assert.equal(isFinishedWeek('2026-12-07', new Date('2026-12-13T23:00:00Z')), true);
  assert.equal(isFinishedWeek('2026-12-09', new Date('2026-12-14T08:00:00Z')), true, 'n\'importe quel jour de la semaine désigne son lundi');
});

test('les semaines proposées sont terminées, la plus récente d\'abord, sans la semaine en cours', () => {
  const weeks = finishedWeeks(new Date('2026-12-10T10:00:00Z'), 4);
  assert.deepEqual(weeks.map((w) => w.value), ['2026-11-30', '2026-11-23', '2026-11-16', '2026-11-09']);
  assert.equal(weeks[0].label, 'Semaine du 30/11/2026 au 06/12/2026');
  assert.ok(!weeks.some((w) => w.value === '2026-12-07'));
  assert.equal(finishedWeeks(new Date('2026-12-14T07:30:00Z'), 1)[0].value, '2026-12-07', 'le lundi à 08:30 Paris la semaine précédente vient de se terminer');
  assert.ok(weeks.every((w) => isFinishedWeek(w.value, new Date('2026-12-10T10:00:00Z'))));
});

test('les barres sont proportionnelles et une semaine vide ne produit aucune division par zéro', () => {
  assert.deepEqual(barHeights([0, 0, 0]), [0, 0, 0]);
  assert.deepEqual(barHeights([100, 50, 0]), [1, 0.5, 0]);
  assert.deepEqual(barHeights([-200, 100]), [1, 0.5]);
});

test('le nom du fichier est celui du serveur', () => {
  assert.equal(reportFileName('2026-W48', 2, 'pdf'), 'ca-hebdomadaire-2026-W48-rev2.pdf');
});
