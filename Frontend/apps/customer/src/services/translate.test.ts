/** Moteur de traduction des textes d'interface : les motifs ne doivent pas abîmer une phrase sans rapport. */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { compile, translate } from '../../../../packages/ui/src/locales/templates.ts';

const exact = { 'Capteurs': 'Sensors', 'Pompes': 'Pumps' };
const patterns = compile([
  ['{} catégorie{}', '{0} categories'],
  ['{} référence{} compatible{}{}', '{0} compatible reference(s){3}'],
  ['{#} référence{} compatible{}', '{0} compatible reference(s)'],
  ['{#} validée{}', '{0} validated'],
  ['du {#} au {#}', 'from {0} to {1}'],
  ['période {}', 'period {0}'],
], exact);
const en = (s: string) => translate(s, exact, patterns);

test('un motif qui compte exige un nombre : une phrase qui finit par « catégorie » reste intacte', () => {
  assert.equal(en('3 catégories'), '3 categories');
  assert.equal(en('Recherche par référence ou catégorie'), 'Recherche par référence ou catégorie');
});

test('la marque de pluriel reste une terminaison, et les suites « A · B » sont traduites élément par élément', () => {
  assert.equal(en('7 références compatibles · 7 validées'), '7 compatible reference(s) · 7 validated');
  assert.equal(en('Pompes · Capteurs · inconnu'), 'Pumps · Sensors · inconnu');
});

test('les morceaux insérés sont traduits à leur tour ; les espaces de bord sont conservés', () => {
  assert.equal(en(' période du 1/11 au 2/11 '), ' period from 1/11 to 2/11 ');
  assert.equal(en('du côté de chez nous'), 'du côté de chez nous');
});
