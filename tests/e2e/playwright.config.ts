/** Configuration Playwright : deux projets (boutique 8081, back-office 8082), un seul worker, applications exportées servies par `serve`. */
import { defineConfig } from '@playwright/test';

/**
 * Tests de bout en bout des fronts web : vrai navigateur (Chromium), applications exportées (`expo export --platform web`),
 * gateway, services, Keycloak et PostgreSQL RÉELS. Les identifiants de test sont lus dans .env au lancement
 * (`node --env-file=../../.env`) : ils ne figurent jamais dans le code ni dans les journaux.
 * Prérequis : `docker compose --profile core up -d`, `npm run export:web -w @reloop/customer` et `-w @reloop/admin`,
 * `npx playwright install chromium`. Les origines 8081 (client) et 8082 (back-office) sont celles déclarées dans Keycloak et la gateway (CORS).
 */
export default defineConfig({
  testDir: './specs',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1, // les scénarios partagent des données de test isolées (RL-TST-E2E-*)
  retries: 0,
  reporter: [['list']],
  globalSetup: './global-setup.ts',
  globalTeardown: './global-teardown.ts',
  use: { trace: 'retain-on-failure', screenshot: 'only-on-failure', video: 'off' },
  projects: [
    { name: 'customer', testMatch: ['customer.spec.ts', 'customer-experience.spec.ts', 'customer-tracking.spec.ts', 'customer-repairs.spec.ts', 'customer-repairs-wizard.spec.ts', 'customer-shell.spec.ts', 'customer-home-video.spec.ts', 'customer-catalog-products.spec.ts', 'customer-assistant.spec.ts', 'customer-design-photos.spec.ts', 'customer-responsive.spec.ts', 'theme-customer.spec.ts', 'customer-offers.spec.ts', 'customer-cart-activity.spec.ts', 'customer-dashboard.spec.ts', 'customer-delivery.spec.ts', 'customer-stripe.spec.ts', 'customer-repairers.spec.ts'], use: { baseURL: 'http://localhost:8081' } },
    { name: 'admin', testMatch: ['admin.spec.ts', 'admin-repairers.spec.ts', 'admin-experience.spec.ts', 'admin-repairs.spec.ts', 'admin-responsive.spec.ts', 'admin-assistant.spec.ts', 'admin-assistant-navigation.spec.ts', 'admin-overview.spec.ts', 'admin-products.spec.ts', 'admin-product-photo.spec.ts', 'admin-image-library.spec.ts', 'admin-reports.spec.ts', 'admin-receipts.spec.ts', 'admin-deliveries.spec.ts', 'admin-alerts.spec.ts', 'admin-weekly-report.spec.ts', 'theme-admin.spec.ts'], use: { baseURL: 'http://localhost:8082' } },
  ],
  webServer: [
    { command: 'npx serve -s ../../Frontend/apps/customer/dist -l 8081', url: 'http://localhost:8081', reuseExistingServer: true, timeout: 60_000 },
    { command: 'npx serve -s ../../Frontend/apps/admin/dist -l 8082', url: 'http://localhost:8082', reuseExistingServer: true, timeout: 60_000 },
  ],
});
