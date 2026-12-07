/** Après la suite : supprime les produits, commandes, paiements et réservations que CETTE exécution a créés, puis libère le verrou si c'est elle qui l'a pris. */
import { execFileSync } from 'node:child_process';
import { rmSync } from 'node:fs';
import { PYTHON, HELPER, GUARD } from './support.ts';

export default async function globalTeardown() {
  try {
    execFileSync(PYTHON, [HELPER, 'cleanup'], { encoding: 'utf8' });
  } finally {
    rmSync(new URL('./.e2e-data.json', import.meta.url), { force: true });
    if (process.env.RELOOP_TEST_RUN_OWNER === '1') execFileSync(PYTHON, [GUARD, 'release', '--token', process.env.RELOOP_TEST_RUN_TOKEN ?? ''], { encoding: 'utf8' });
  }
}
