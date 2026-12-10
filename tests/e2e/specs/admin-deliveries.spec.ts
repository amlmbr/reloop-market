/**
 * Rubrique Livraisons du back-office et espace livreur (ADR-031), dans un vrai navigateur et la vraie pile : la logistique prépare et affecte avec proposition expliquée et motif,
 * le livreur (autre compte, téléphone) prend en charge, signale un incident, recommence et confirme ; droits par rôle ; le client voit sa chronologie sans l'identité du livreur.
 * Les livreurs de démonstration sont synthétiques (graine) ; courier.a déclare sa disponibilité depuis l'écran puis la retire.
 */
import { test, expect, type Page } from '@playwright/test';
import { data, helper, loginAdminOk } from '../support.ts';

const newOrder = () => helper('order', 'customer', data().ok, 1) as { id: number };

async function openDelivery(page: Page, orderId: number) {
  await page.getByTestId('delivery-search').fill(String(orderId));
  const row = page.locator('[data-testid^="delivery-row-"]').first();
  await expect(row).toBeVisible();
  await row.click();
  await expect(page.getByTestId('delivery-detail')).toBeVisible();
}

test('la logistique prépare, se fait proposer un livreur expliqué, affecte avec motif ; le livreur mène la mission jusqu\'à la livraison', async ({ page, browser }) => {
  const { id } = newOrder();
  helper('prepare', id);
  await loginAdminOk(page, 'logistics.demo', '/deliveries');
  await expect(page.getByTestId('page-title')).toHaveText('Livraisons');
  await expect(page.getByTestId('delivery-counters')).toContainText('À préparer');
  await openDelivery(page, id);
  await expect(page.getByTestId('delivery-detail-status')).toHaveText('À préparer');
  await page.getByTestId('delivery-ready').click();
  await expect(page.getByTestId('delivery-detail-status')).toHaveText('Prête');

  // proposition expliquée : zone, disponibilité, capacité, charge ; les profils sans compte sont écartés avec la raison
  await page.getByTestId('delivery-suggest').click();
  await expect(page.getByTestId('delivery-suggestion')).toContainText('Aucun trajet optimal');
  await expect(page.getByTestId('delivery-suggestion')).toContainText(/Écarté : .*disponibilité non déclarée/);
  // courier.a n'est pas encore déclaré disponible : l'affecter exige un motif
  await page.getByTestId('courier-1').click();
  await expect(page.getByTestId('delivery-reason')).toBeVisible();
  await page.getByTestId('delivery-reason').fill('affectation par téléphone');
  await page.getByTestId('delivery-assign').click();
  await expect(page.getByTestId('delivery-detail-status')).toHaveText('Affectée');
  await expect(page.getByTestId('delivery-courier')).toContainText('Camille');
  await expect(page.getByTestId('delivery-history')).toContainText('Livreur affecté');
  await expect(page.getByTestId('delivery-history')).toContainText('affectation par téléphone');

  // espace livreur (téléphone) : seul le livreur agit ; il ne voit que ses missions
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, baseURL: 'http://localhost:8082' });
  const phone = await ctx.newPage();
  await loginAdminOk(phone, 'courier.a', '/courier');
  await expect(phone).toHaveURL(/\/courier/);
  await expect(phone.getByTestId('nav-overview')).toHaveCount(0);                                      // aucun autre écran du back-office
  await expect(phone.getByTestId('courier-profile')).toContainText('Camille Coursier');
  await phone.getByTestId('courier-availability').click();
  await expect(phone.getByTestId('courier-availability')).toContainText('Je suis disponible');
  const row = phone.locator('[data-testid^="mission-row-"]').filter({ hasText: /LIV-/ }).first();
  await expect(row).toBeVisible();
  await phone.getByTestId('courier-tab-active').click();
  await phone.getByTestId(`mission-row-${await helperDelivery(id)}`).click();
  await expect(phone.getByTestId('mission-status')).toHaveText('Affectée');
  await expect(phone.getByTestId('mission-address')).toBeVisible();
  await phone.getByTestId('mission-pickup').click();
  await expect(phone.getByTestId('mission-status')).toHaveText('Prise en charge');
  await phone.getByTestId('mission-start').click();
  await expect(phone.getByTestId('mission-status')).toHaveText('En livraison');
  // incident : « autre » exige une note ; la tentative échoue
  await phone.getByTestId('incident-OTHER').click();
  await expect(phone.getByTestId('mission-incident')).toBeDisabled();
  await phone.getByTestId('incident-CUSTOMER_ABSENT').click();
  await phone.getByTestId('incident-note').fill('personne à l\'accueil');
  await phone.getByTestId('mission-incident').click();
  await expect(phone.getByTestId('mission-status')).toHaveText('Tentative échouée');
  await phone.getByTestId('mission-start').click();                                                   // nouvelle tentative
  await expect(phone.getByTestId('mission-status')).toHaveText('En livraison');
  await phone.getByTestId('mission-received-by').fill('Mme Martin');
  await phone.getByTestId('mission-confirm').click();
  await expect(phone.getByTestId('mission-done')).toContainText('Mme Martin');
  await phone.getByTestId('mission-close').click();
  await phone.getByTestId('courier-tab-history').click();
  await expect(phone.locator('[data-testid^="mission-row-"]').first()).toContainText('LIV-');
  await phone.getByTestId('courier-tab-active').click();
  await phone.getByTestId('courier-availability').click();                                            // remet la disponibilité comme elle était
  await expect(phone.getByTestId('courier-availability')).toContainText('Je suis indisponible');
  await ctx.close();

  // la logistique voit la livraison terminée, l'incident et toute la chronologie
  await page.getByTestId('delivery-detail-close').click();
  await page.getByTestId('state-DELIVERED').click();
  await openDelivery(page, id);
  await expect(page.getByTestId('delivery-detail-status')).toHaveText('Livrée');
  await expect(page.getByTestId('delivery-proof')).toContainText('Mme Martin');
  await expect(page.getByTestId('delivery-incidents')).toContainText('Client absent');
  await expect(page.getByTestId('delivery-history')).toContainText('Nouvelle tentative');
});

function helperDelivery(orderId: number): number {
  return (helper('delivery-id', orderId) as { id: number }).id;
}

test('droits : l\'analyste lit sans agir, le commercial n\'a pas la rubrique, le livreur n\'a pas le back-office', async ({ page, browser }) => {
  const { id } = newOrder();
  helper('prepare', id);
  await loginAdminOk(page, 'analyst.demo', '/deliveries');
  await openDelivery(page, id);
  await expect(page.getByTestId('delivery-actions')).toHaveCount(0);
  await expect(page.getByText('Lecture seule')).toBeVisible();
  const sales = await browser.newContext({ baseURL: 'http://localhost:8082' });
  const p2 = await sales.newPage();
  await loginAdminOk(p2, 'sales.demo', '/deliveries');
  await expect(p2.getByTestId('no-right')).toBeVisible();
  await sales.close();
  const c = await browser.newContext({ baseURL: 'http://localhost:8082' });
  const p3 = await c.newPage();
  await loginAdminOk(p3, 'courier.b', '/orders');                                                     // tentative d'ouvrir une page du back-office : renvoyé vers l'espace livreur
  await expect(p3).toHaveURL(/\/courier/);
  await expect(p3.getByTestId('courier-profile')).toContainText('Basile');
  await c.close();
});
