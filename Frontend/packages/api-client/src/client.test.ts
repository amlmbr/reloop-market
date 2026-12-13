/** Tests du client d'API : en-têtes, erreurs normalisées, délais, corrélation. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApiClient, ApiError, NetworkError, describeError } from './index.ts';

type Call = { url: string; init: RequestInit };

/** Faux fetch : sert UNIQUEMENT à tester la logique du client (en-têtes, erreurs, renouvellement). Les comportements serveur sont testés sur les services réels. */
function fake(responses: { status: number; body?: unknown; headers?: Record<string, string> }[]) {
  const calls: Call[] = [];
  const impl = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    const r = responses.shift() ?? { status: 200, body: {} };
    return new Response(r.body === undefined ? '' : JSON.stringify(r.body), { status: r.status, headers: r.headers });
  }) as unknown as typeof fetch;
  return { impl, calls };
}

const base = { baseUrl: 'http://gw', getToken: async () => 'tok-1' };

test("envoie le jeton Bearer et l'Idempotency-Key, jamais de prix ni de total", async () => {
  const f = fake([{ status: 201, body: { id: 5 } }]);
  const api = createApiClient({ ...base, fetchImpl: f.impl });
  await api.createOrder([{ product_id: 1001, quantity: 2 }], 'key-12345678');
  const h = f.calls[0].init.headers as Record<string, string>;
  assert.equal(h.Authorization, 'Bearer tok-1');
  assert.equal(h['Idempotency-Key'], 'key-12345678');
  assert.deepEqual(JSON.parse(String(f.calls[0].init.body)), { items: [{ product_id: 1001, quantity: 2 }] });
});

test("l'activité du panier part vers /v1/carts/activity avec une clé, sans prix ni identifiant de client", async () => {
  const f = fake([{ status: 202, body: { items_count: 1, units: 3 } }]);
  const api = createApiClient({ ...base, fetchImpl: f.impl });
  const out = await api.recordCartActivity([{ product_id: 1001, quantity: 3 }], 'cart-12345678');
  assert.deepEqual(out, { items_count: 1, units: 3 });
  assert.equal(f.calls[0].url, 'http://gw/v1/carts/activity');
  assert.equal(f.calls[0].init.method, 'POST');
  assert.equal((f.calls[0].init.headers as Record<string, string>)['Idempotency-Key'], 'cart-12345678');
  assert.deepEqual(JSON.parse(String(f.calls[0].init.body)), { items: [{ product_id: 1001, quantity: 3 }] });
});

test('une erreur Problem devient une ApiError typée avec correlation_id', async () => {
  const f = fake([{ status: 403, body: { status: 403, code: 'FORBIDDEN', detail: 'droit insuffisant', correlation_id: 'c-1' } }]);
  const api = createApiClient({ ...base, fetchImpl: f.impl });
  await assert.rejects(api.warehouses(), (e: ApiError) => e instanceof ApiError && e.status === 403 && e.code === 'FORBIDDEN' && e.correlationId === 'c-1' && e.isForbidden);
});

test('429 expose Retry-After et un message utilisateur', async () => {
  const f = fake([{ status: 429, body: { code: 'RATE_LIMITED', detail: 'x' }, headers: { 'retry-after': '3' } }]);
  const api = createApiClient({ ...base, fetchImpl: f.impl });
  await assert.rejects(api.orders({}), (e: ApiError) => { assert.equal(e.retryAfterSeconds, 3); assert.match(describeError(e), /3 s/); return true; });
});

test('un échec réseau est une NetworkError, distincte d\'un refus', async () => {
  const impl = (async () => { throw new TypeError('fetch failed'); }) as unknown as typeof fetch;
  const api = createApiClient({ ...base, fetchImpl: impl });
  await assert.rejects(api.orders({}), (e: Error) => e instanceof NetworkError && !(e instanceof ApiError));
});

test('un timeout est signalé comme tel (résultat serveur inconnu)', async () => {
  const impl = ((_u: string, init: RequestInit) => new Promise((_res, rej) => { init.signal!.addEventListener('abort', () => rej(Object.assign(new Error('aborted'), { name: 'AbortError' }))); })) as unknown as typeof fetch;
  const api = createApiClient({ ...base, timeoutMs: 30, fetchImpl: impl });
  await assert.rejects(api.orders({}), (e: NetworkError) => e instanceof NetworkError && e.timedOut);
});

test('401 : un seul renouvellement puis une seule nouvelle tentative, pas de boucle', async () => {
  const f = fake([{ status: 401, body: { code: 'UNAUTHENTICATED' } }, { status: 200, body: { items: [], total: 0, page: 1, page_size: 20 } }]);
  let renewals = 0, token = 'old';
  const api = createApiClient({ baseUrl: 'http://gw', getToken: async () => token, fetchImpl: f.impl, onUnauthorized: async () => { renewals++; token = 'new'; return true; } });
  await api.orders({});
  assert.equal(renewals, 1);
  assert.equal((f.calls[1].init.headers as Record<string, string>).Authorization, 'Bearer new');
  const f2 = fake([{ status: 401, body: { code: 'UNAUTHENTICATED' } }, { status: 401, body: { code: 'UNAUTHENTICATED' } }]);
  const api2 = createApiClient({ ...base, fetchImpl: f2.impl, onUnauthorized: async () => true });
  await assert.rejects(api2.orders({}), (e: ApiError) => e.isUnauthorized);
  assert.equal(f2.calls.length, 2, 'une seule nouvelle tentative');
});

test('401 sans renouvellement possible : erreur directe', async () => {
  const f = fake([{ status: 401, body: { code: 'UNAUTHENTICATED' } }]);
  const api = createApiClient({ ...base, fetchImpl: f.impl, onUnauthorized: async () => false });
  await assert.rejects(api.orders({}), (e: ApiError) => e.isUnauthorized);
  assert.equal(f.calls.length, 1);
});

test('erreur GraphQL : code applicatif remonté malgré le statut HTTP 200', async () => {
  const f = fake([{ status: 200, body: { errors: [{ message: 'droit insuffisant', extensions: { code: 'FORBIDDEN', correlation_id: 'g-1' } }], data: null } }]);
  const api = createApiClient({ ...base, fetchImpl: f.impl });
  await assert.rejects(api.archiveProduct(1001, 1), (e: ApiError) => e.code === 'FORBIDDEN' && e.correlationId === 'g-1');
});

test('la requête de disponibilité sérialise les identifiants', async () => {
  const f = fake([{ status: 200, body: [] }]);
  const api = createApiClient({ ...base, fetchImpl: f.impl });
  await api.availability([1001, 1002]);
  assert.equal(f.calls[0].url, 'http://gw/v1/availability?product_ids=1001%2C1002');
});

const reference = { productId: 7, sku: 'RL-7' };

test('boutique : la disponibilité GraphQL prend la forme de /v1/availability, références compatibles comprises', async () => {
  const f = fake([{ status: 200, body: { data: { product: { ...reference, availability: { quantityAvailable: 3, status: 'LOW' }, compatibleProducts: [{ productId: 8, availability: null }] } } } }]);
  const p = await createApiClient({ ...base, fetchImpl: f.impl }).shopProduct(7);
  assert.deepEqual(p?.availability, { product_id: 7, quantity_available: 3, status: 'LOW' });
  assert.equal(p?.compatibleProducts?.[0].availability, null);
});

test('boutique : Stock injoignable = disponibilité inconnue (null), le catalogue reste lisible ; toute autre erreur reste une erreur', async () => {
  const page = { total: 1, page: 1, pageSize: 20, items: [{ ...reference, availability: null }] };
  const f = fake([
    { status: 200, body: { data: { products: page }, errors: [{ message: 'stock', path: ['products', 'items', 0, 'availability'], extensions: { code: 'STOCK_UNAVAILABLE' } }] } },
    { status: 200, body: { data: { products: page }, errors: [{ message: 'refus', path: ['products'], extensions: { code: 'FORBIDDEN' } }] } },
  ]);
  const api = createApiClient({ ...base, fetchImpl: f.impl });
  assert.equal((await api.shopProducts({})).items[0].availability, null);
  await assert.rejects(api.shopProducts({}), (e: ApiError) => e.code === 'FORBIDDEN');
});

test('panier et favoris : les identifiants partent par lots de 100, avec la disponibilité', async () => {
  const f = fake([
    { status: 200, body: { data: { productsByIds: [{ productId: 1, availability: { quantityAvailable: 2, status: 'LOW' } }] } } },
    { status: 200, body: { data: { productsByIds: [{ productId: 101, availability: null }] } } },
  ]);
  const ids = Array.from({ length: 101 }, (_, i) => i + 1);
  const found = await createApiClient({ ...base, fetchImpl: f.impl }).shopProductsByIds(ids);
  assert.deepEqual(found.map((p) => [p.productId, p.availability?.quantity_available ?? null]), [[1, 2], [101, null]]);
});

test("l'envoi d'une photographie part en multipart SANS Content-Type fixé à la main, avec le jeton et la provenance", async () => {
  const f = fake([{ status: 201, body: { id: 'a'.repeat(32), path: '/v1/catalog/images/x.jpg' } }]);
  const api = createApiClient({ ...base, fetchImpl: f.impl });
  const file = new File([new Uint8Array([0xff, 0xd8, 0xff])], 'p.jpg', { type: 'image/jpeg' });
  await api.uploadProductImage(12, file, { representation: 'model', alt: 'Vanne', credit: 'ReLoop', license: 'Photo propre', source: '' });
  assert.equal(f.calls[0].url, 'http://gw/v1/catalog/products/12/images');
  const h = f.calls[0].init.headers as Record<string, string>;
  assert.equal(h.Authorization, 'Bearer tok-1');
  assert.equal(h['Content-Type'], undefined, 'la frontière multipart est posée par le navigateur');
  const form = f.calls[0].init.body as FormData;
  assert.ok(form instanceof FormData && form.get('file') instanceof File);
  assert.deepEqual(['representation', 'alt', 'credit', 'license'].map((k) => form.get(k)), ['model', 'Vanne', 'ReLoop', 'Photo propre']);
});

test("un refus d'envoi (image invalide, stockage absent) devient une erreur typée lisible", async () => {
  const f = fake([{ status: 503, body: { code: 'image_storage_unavailable', detail: "Stockage d'images indisponible" } }]);
  const api = createApiClient({ ...base, fetchImpl: f.impl });
  await assert.rejects(api.uploadProductImage(1, new Blob(['x']), { representation: 'family', alt: 'a', credit: 'b', license: 'c' }), (e: ApiError) => e.status === 503 && e.code === 'image_storage_unavailable');
});
