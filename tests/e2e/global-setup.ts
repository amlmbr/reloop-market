/** Avant la suite : prend le verrou exclusif de l'exécution (tests/run_guard.py), puis crée les données de test isolées (RL-TST-<exécution>-E2E-*) via helper.py. */
import { execFileSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';
import { PYTHON, HELPER, GUARD } from './support.ts';

export default async function globalSetup() {
  let out: string;
  try {
    // Le détenteur du verrou est CE processus (pas la commande Python qui rend la main aussitôt). Hérité tel quel si le lanceur officiel l'a déjà pris.
    out = execFileSync(PYTHON, [GUARD, 'acquire', '--label', 'e2e', '--pid', String(process.pid)], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
  } catch (e) {
    throw new Error(`Exécution e2e refusée : ${(e as { stderr?: string }).stderr ?? e}`);
  }
  const run = JSON.parse(out.trim().split('\n').pop()!) as { run_id: string; token: string; owner: boolean };
  process.env.RELOOP_TEST_RUN_ID = run.run_id;      // hérité par les workers et par chaque appel à helper.py
  process.env.RELOOP_TEST_RUN_TOKEN = run.token;
  process.env.RELOOP_TEST_RUN_OWNER = run.owner ? '1' : '0';
  const data = execFileSync(PYTHON, [HELPER, 'setup'], { encoding: 'utf8' });
  writeFileSync(new URL('./.e2e-data.json', import.meta.url), data.trim().split('\n').pop()!);
}
