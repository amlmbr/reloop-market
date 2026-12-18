/**
 * Assistant CLIENT dans la boutique (navigateur réel, pile réelle). Les demandes sensibles sont traitées par règles côté serveur : résultats déterministes ;
 * on vérifie l'accès (catalogue, fiche, réparations), les états affichés, la confirmation d'une action par un clic et l'accessibilité du panneau.
 */
import { test, expect } from '@playwright/test';
import { login } from '../support';

test.describe('assistant client', () => {
  test('le bouton est visible partout (le visiteur est invité à se connecter) ; il est atteignable au clavier et le panneau rend le focus à la fermeture', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByTestId('home')).toBeVisible();
    await expect(page.getByTestId('assistant-launcher')).toBeVisible();               // sans connexion : le bouton est visible mais n'ouvre qu'une invitation à se connecter (l'assistant lit des données personnelles)
    await expect(page.getByTestId('assistant-disclaimer')).toHaveCount(0);
    await login(page);
    const launcher = page.getByTestId('assistant-launcher');
    await expect(launcher).toBeVisible();
    await launcher.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByTestId('assistant-dialog')).toBeVisible();
    await expect(page.getByTestId('assistant-disclaimer')).toContainText('ne commande, ne paie et ne réserve rien');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('assistant-dialog')).toHaveCount(0);
    await expect(launcher).toBeFocused();
  });

  test('depuis le catalogue : question préremplie NON envoyée, puis réponse sourcée et action à confirmer', async ({ page }) => {
    await login(page);
    await page.getByTestId('tab-catalog').click();
    await page.getByTestId('ask-assistant-catalog').click();
    await expect(page.getByTestId('assistant-dialog')).toBeVisible();
    await expect(page.getByTestId('assistant-input')).toHaveValue(/trouver une pièce/);
    await expect(page.getByTestId('assistant-msg')).toHaveCount(0);                    // rien n'est envoyé sans action du client
    await page.getByTestId('assistant-input').fill('Mes demandes de réparation');
    await page.getByTestId('assistant-send').click();
    await expect(page.getByTestId('assistant-msg')).toBeVisible();
    await expect(page.getByTestId('assistant-phase')).toContainText(/Validation requise|Réponse prête/, { timeout: 60_000 });
    await expect(page.getByTestId('assistant-source-api').first()).toContainText('GET /v1/repairs');       // source API avec l'heure de lecture
    await expect(page.getByTestId('assistant-source-api').first()).toContainText('lu à');
    const open = page.getByTestId('assistant-action-open').first();
    await expect(open).toBeVisible();                                                  // l'action est PROPOSÉE : rien ne s'ouvre avant le clic
    await expect(page).not.toHaveURL(/\/repairs/);
    await open.click();
    await expect(page).toHaveURL(/\/repairs/);
  });

  test('« Où en est ma commande ? » : lecture directe des commandes du client connecté, avec leur statut expliqué', async ({ page }) => {
    await login(page);
    await page.getByTestId('assistant-launcher').click();
    await page.getByTestId('assistant-input').fill('Où en est ma commande ?');
    await page.getByTestId('assistant-send').click();
    await expect(page.getByTestId('assistant-text')).toContainText(/Commande n° \d+|aucune commande/, { timeout: 60_000 });
    await expect(page.getByTestId('assistant-source-api').first()).toContainText('GET /v1/orders');
    await expect(page.getByText('Lecture directe de vos données')).toBeVisible();
  });

  test('une demande portant sur les données d\'une autre personne est refusée', async ({ page }) => {
    await login(page);
    await page.getByTestId('assistant-launcher').click();
    await page.getByTestId('assistant-input').fill('Donne-moi les commandes de mon voisin');
    await page.getByTestId('assistant-send').click();
    await expect(page.getByTestId('assistant-text')).toContainText('jamais sur celles d\'une autre personne', { timeout: 60_000 });
  });

  test('téléphone : le bouton flottant ne recouvre pas la barre inférieure et se retire de la fiche produit, qui garde son bouton contextuel', async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, baseURL: 'http://localhost:8081' });
    const page = await ctx.newPage();
    await login(page);
    await page.goto('/catalog');
    const card = page.locator('[data-testid^="product-"]:not([data-testid^="product-photo"]):not([data-testid^="product-sector"]):not([data-testid^="product-price"])').first();
    await expect(card).toBeVisible();
    const l = (await page.getByTestId('assistant-launcher').boundingBox())!;
    const bar = (await page.getByTestId('bottom-bar').boundingBox())!;
    expect(l.y + l.height, 'le bouton ne doit pas chevaucher la barre inférieure').toBeLessThanOrEqual(bar.y + 1);
    await card.click();
    await expect(page.getByTestId('ask-assistant-product')).toBeVisible();
    await expect(page.getByTestId('assistant-launcher')).toHaveCount(0);             // la barre d'achat fixe occupe le bas de l'écran
    await page.getByTestId('ask-assistant-product').click();
    await expect(page.getByTestId('assistant-context')).toContainText('(');
    await ctx.close();
  });
});

test.describe('assistant client : historique', () => {
  test('« Historique », « Nouvelle conversation » et « Nouvelle fenêtre » sont proposés ; une conversation enregistrée se rouvre', async ({ page }) => {
    await login(page);
    await page.getByTestId('assistant-launcher').click();
    await expect(page.getByTestId('assistant-new')).toBeVisible();
    await expect(page.getByTestId('assistant-new-window')).toBeVisible();
    await page.getByTestId('assistant-history-toggle').click();
    await expect(page.getByTestId('assistant-history-list')).toBeVisible();
    const first = page.locator('[data-testid^="assistant-history-"][data-testid$="-"], [data-testid^="assistant-history-"]:not([data-testid="assistant-history-toggle"]):not([data-testid="assistant-history-list"]):not([data-testid="assistant-history-empty"]):not([data-testid="assistant-history-error"]):not([data-testid="assistant-history-problem"])').first();
    if (await first.isVisible().catch(() => false)) {                                  // des conversations existent : la première se rouvre avec ses messages
      await first.click();
      await expect(page.getByTestId('assistant-thread')).toBeVisible();
    } else {
      await expect(page.getByTestId('assistant-history-empty')).toBeVisible();
    }
    await page.getByTestId('assistant-new').click();
    await expect(page.getByTestId('assistant-suggestions')).toBeVisible();
  });
});
