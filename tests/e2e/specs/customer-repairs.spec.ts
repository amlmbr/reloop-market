/** Parcours réparations côté client : demande, propositions expliquées, acceptation, refus. */
import { expect, test } from '@playwright/test';
import { helper, login } from '../support.ts';

type Setup = { model: string; valid: number; doc: number; nounit: number; unit_a: string; serial_a: string; unit_doc: string };
const setup = () => helper('repairs-setup') as unknown as Setup;
const unitStatus = (id: string) => (helper('unit-status', id) as { status: string }).status;

async function openRepairs(page: import('@playwright/test').Page) {
  await page.getByTestId('tab-home').click();
  await page.getByTestId('home-repairs').click();
  await expect(page.getByTestId('repair-form')).toBeVisible();
}

test.describe('Réparations (client)', () => {
  test('parcours complet : propositions expliquées, rien de réservé, acceptation explicite, annulation', async ({ page }) => {
    const s = setup();
    await login(page);
    await openRepairs(page);
    // validation locale, avant tout appel
    await page.getByTestId('rf-next').click();
    await expect(page.getByTestId('rf-problems')).toContainText('modèle');
    await page.getByRole('radio', { name: `Modèle ${s.model}` }).click();
    await page.getByTestId('rf-next').click();
    await page.getByTestId('rf-category-PUMP').click();
    await page.getByTestId('rf-next').click();
    await page.getByTestId('rf-symptom').fill('La pompe fuit au niveau du joint');
    await page.getByTestId('rf-budget').fill('500');
    await page.getByTestId('rf-submit').click();

    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
    await expect(page.getByTestId('repair').getByTestId('repair-status-MATCHED')).toBeVisible();
    await expect(page.getByTestId('repair-message')).toContainText("Rien n'est réservé");
    await expect(page.getByTestId('proposal-1')).toContainText('E2E Pompe validée');
    await expect(page.getByTestId('proposal-score-1')).toHaveText('Score 100/100')  // 70 compatibilité validée + 10 catégorie demandée + 20 grade A;
    await expect(page.getByTestId('proposal-explanation-1')).toHaveCount(0);            // les raisons sont dans le volet fermé « Pourquoi cette pièce ? »
    await page.getByTestId('proposal-why-1').click();
    await expect(page.getByTestId('proposal-why-1')).toHaveAttribute('aria-expanded', 'true');
    await expect(page.getByTestId('proposal-explanation-1')).toContainText('Compatibilité validée avec');
    await expect(page.getByTestId('proposal-explanation-1')).toContainText('grade A');
    await expect(page.getByTestId('proposal-explanation-1')).toContainText('+70');
    await expect(page.getByTestId('proposal-explanation-1')).toContainText('+10');
    await expect(page.getByTestId('proposal-2')).toContainText('non validée');
    await page.getByTestId('proposal-why-2').click();
    await expect(page.getByTestId('proposal-explanation-2')).toContainText('à vérifier');
    await expect(page.getByTestId('excluded-list')).toContainText('E2E Pompe sans exemplaire');
    await expect(page.getByTestId('excluded-list')).toContainText('aucun exemplaire');
    expect(unitStatus(s.unit_a)).toBe('IN_STOCK'); // la correspondance ne réserve RIEN

    await page.getByTestId('accept-1').click();
    await expect(page.getByTestId('repair').getByTestId('repair-status-ACCEPTED')).toBeVisible();
    await expect(page.getByTestId('repair-message')).toContainText('Pièce réservée');
    await expect(page.getByTestId('proposal-status-1')).toContainText('Acceptée');
    await expect(page.getByTestId('repair-history')).toContainText('Pièce acceptée et réservée');
    expect(unitStatus(s.unit_a)).toBe('RESERVED'); // seule la décision de l'utilisateur réserve

    await page.getByTestId('cancel-repair').click();
    await page.getByTestId('cancel-confirm').click();
    await expect(page.getByTestId('repair').getByTestId('repair-status-CANCELLED')).toBeVisible();
    expect(unitStatus(s.unit_a)).toBe('IN_STOCK'); // l'annulation rend la pièce
  });

  test('un client ne voit pas la demande d\'un autre : « introuvable »', async ({ page }) => {
    const s = setup();
    const r = helper('repair-create', 'customer', s.model) as { id: string };
    await login(page, 'customer.b');
    await page.goto(`/repairs/${r.id}`);
    await expect(page.getByTestId('repair-missing')).toBeVisible();
    await expect(page.getByTestId('repair-title')).toHaveCount(0);
  });

  test('la pièce proposée est attribuée à un autre entre-temps : refus clair, puis nouvelle recherche', async ({ page }) => {
    const s = setup();
    await login(page);
    await openRepairs(page);
    await page.getByRole('radio', { name: `Modèle ${s.model}` }).click();
    await page.getByTestId('rf-next').click();
    await page.getByTestId('rf-next').click();
    await page.getByTestId('rf-symptom').fill('Panne de pression');
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('proposal-1')).toContainText('E2E Pompe validée');
    helper('unit-reserve', s.unit_a); // quelqu'un d'autre réserve l'exemplaire
    await page.getByTestId('accept-1').click();
    await expect(page.getByTestId('repair-action-error')).toContainText('relancez la recherche');
    await expect(page.getByTestId('repair').getByTestId('repair-status-MATCHED')).toBeVisible(); // aucune réservation fantôme : la demande reste ouverte
    await expect(page.getByTestId('proposal-status-1')).toContainText('Plus disponible');
    await page.getByTestId('rematch').click();
    await expect(page.getByTestId('proposal-1')).toContainText('E2E Pompe documentée');
  });

  test('service indisponible : erreur visible avec nouvelle tentative explicite', async ({ page }) => {
    await login(page);
    await page.route('**/v1/repairs?**', (r) => r.fulfill({ status: 503, headers: { 'access-control-allow-origin': 'http://localhost:8081' }, contentType: 'application/problem+json', body: JSON.stringify({ status: 503, code: 'UPSTREAM_UNAVAILABLE', title: 'Service Unavailable', correlation_id: 'e2e-rep-1' }) }));
    await page.getByTestId('tab-home').click();
    await page.getByTestId('home-repairs').click();
    await expect(page.getByTestId('repairs-error')).toContainText('e2e-rep-1');
    await page.unroute('**/v1/repairs?**');
    await page.getByRole('button', { name: 'Réessayer' }).click();
    await expect(page.getByTestId('repairs-error')).toHaveCount(0);
  });

  test("rail « Pour votre atelier » (A4) : après une demande, seules des pièces éligibles sont proposées, avec leurs raisons", async ({ page }) => {
    const s = setup();
    await login(page);
    await openRepairs(page);
    await page.getByRole('radio', { name: `Modèle ${s.model}` }).click();
    await page.getByTestId('rf-next').click();
    await page.getByTestId('rf-next').click();
    await page.getByTestId('rf-symptom').fill('Pompe hors service pour le rail');
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
    await page.getByTestId('tab-home').click();                          // l'accueil reste monté sous le détail : deux boutons identiques existent, on clique le visible
    await page.locator('[data-testid="home-repairs"]:visible').click();
    await expect(page.locator('[data-testid="repair-form"]:visible')).toBeVisible();
    const rail = page.locator('[data-testid="workshop-rail"]:visible');
    await expect(rail).toBeVisible();
    await expect(rail.getByTestId('rail-item').first()).toBeVisible({ timeout: 30_000 });
    await expect(rail.getByTestId('rail-reasons').first()).toContainText(/Compatibilit/);
    await expect(rail.getByTestId('rail-note')).toContainText('pas une probabilité');
  });

  test("pièces complémentaires (A5) : le dossier garde la pièce principale et mémorise les autres, annoncées comme servant au plan d'achats", async ({ page }) => {
    const s = setup();
    await login(page);
    await openRepairs(page);
    await page.getByRole('radio', { name: `Modèle ${s.model}` }).click();
    await page.getByTestId('rf-next').click();
    await expect(page.getByTestId('rf-extra')).toHaveCount(0);                    // pas de pièce complémentaire sans catégorie principale
    await page.getByTestId('rf-category-PUMP').click();
    await expect(page.getByTestId('rf-extra')).toBeVisible();
    await page.getByTestId('rf-extra-add').click();
    await expect(page.getByTestId('rf-extra-PUMP')).toHaveCount(0);               // la catégorie principale n'est pas proposée en doublon
    await page.getByTestId('rf-extra-MOTOR').click();
    await expect(page.getByTestId('rf-extra-MOTOR')).toHaveAttribute('aria-checked', 'true');
    await page.getByTestId('rf-next').click();
    await page.getByTestId('rf-symptom').fill('Pompe et moteur à remplacer');
    await page.getByTestId('rf-submit').click();
    await expect(page.getByTestId('repair-title')).toHaveText(s.model);
    await expect(page.getByTestId('repair-extra-parts')).toContainText(/Moteur/i);
  });
});
