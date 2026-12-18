/**
 * Client d'API ReLoop (gateway). Fonctionne sur mobile et web (fetch). Principes :
 *  - l'access token vient d'un fournisseur injecté (jamais stocké ici) et part en `Authorization: Bearer` ; jamais l'ID token ;
 *  - toute erreur serveur devient une `ApiError` typée (status, code, correlation_id) ; un échec réseau est `NetworkError`,
 *    distinct d'un refus : un timeout ne dit rien du résultat côté serveur ;
 *  - un 401 déclenche `onUnauthorized` (une seule fois en vol) pour renouveler/terminer la session, sans boucle ;
 *  - les créations de commande exigent une `Idempotency-Key` fournie par l'appelant : la MÊME clé doit être rejouée
 *    en cas de nouvelle tentative, jamais une clé neuve ;
 *  - aucun prix ni total n'est envoyé : le serveur les calcule.
 */
import type { Availability, CartActivity, Customer, CustomerPage, OrderDetail, OrderInput, OrderPage, Order, Product, ProductFilter, ProductPage, ProductSort, ShopProduct, ShopProductPage, Reservation, StockPage, Warehouse, EquipmentModel, PurchasePlan, DemandForecast, RepairInput, RepairPage, RepairRequest, Repairer, RepairerInput, RepairerPage, RepairAssignment, RepairerSuggestions, UnitDetail, UnitPage, PartRecommendations, BasketRecommendations, Quote, CancelInput, PaymentSession, Delivery, DeliveryDetail, DeliveryPage, Courier, CourierSuggestion, AlertIncidentDetail, AlertIncidentPage, WeeklyRevenueReportPage, WeeklyRevenueReportDetail, WeeklyRevenueReportRequest, AlertSubscription, AlertSubscriptionInput, AssistantStatus, AssistantChatAccepted, AssistantTask, CustomerAssistantTask, AssistantUiAction, LibraryImage, LibraryPage, ReferentialEntry, Referentials, Tracking, MonthlyRevenue } from '@reloop/shared-types';

export interface Indicator { name: string; available: boolean; value: number | null; unit?: string; definition: string; period?: { from?: string; to?: string }; computed_at?: string | null; source?: string }
export interface DashboardSummary { indicators: Indicator[]; low_stock_products?: { product_id: number; warehouse_id: number; quantity_on_hand: number; quantity_reserved: number; quantity_available: number }[] }
export interface PipelineEntry { last_batch_id: number; last_event_time: string | null; processed_at: string; age_seconds: number; stale: boolean; events_valid: number; events_invalid: number; events_duplicate: number; events_late: number }
export interface PipelineStatus { available: boolean; pipelines: Record<string, PipelineEntry> }
export type AlertType = 'LOW_STOCK' | 'WAREHOUSE_SATURATION' | 'PAYMENT_FAILURE' | 'ORDER_SPIKE' | 'CART_ABANDONED';
export interface LiveAlert { id: string; type: AlertType; severity: 'INFO' | 'WARNING' | 'CRITICAL'; raised_at: string; message: string; subject?: string | null }
export interface SalesPoint { hour: string; orders: number; revenue_cents?: number }
export interface Movement { id: number; product_id: number; warehouse_id: number; movement_type: string; quantity_delta: number; reserved_delta: number; reservation_id?: string | null; reference?: string | null; occurred_at: string }

/** Ligne d'un brouillon d'achat (A9) : quantités et coûts en centimes, couverture des demandes de réparation. */
export interface ProposalLine { product_id: number; sku?: string; quantity: number; unit_cost_cents: number; demands?: string[]; covers?: { demand_id: string; part_category?: string | null }[] }
/** Couverture d'un dossier dans un brouillon MULTI-pièces : `STOCK` = déjà couverte (jamais une ligne d'achat), `PURCHASE` = à acheter (ligne du brouillon). */
export interface ProposalCoverage { demand_id: string; equipment_model: string; status?: 'COVERED' | 'INCOMPLETE'; missing?: string[]; parts: { category: string; product_id: number; sku: string; coverage: 'STOCK' | 'PURCHASE'; quantity_to_buy: number; unit_cost_cents: number }[] }
export interface PurchaseProposal {
  id: string; status: 'DRAFT' | 'PENDING_APPROVAL' | 'APPROVED' | 'REJECTED' | 'EXECUTING' | 'COMPLETED' | 'FAILED' | 'EXPIRED';
  version: number; content_hash: string; supplier: string; created_by: string; created_at: string; expires_at: string;
  budget_cents?: number; approved_by?: string | null; decision_note?: string | null;
  content: { budget_cents: number; total_cents: number; lines: ProposalLine[]; parts_mode?: 'multi'; coverage?: ProposalCoverage[]; already_covered?: Omit<ProposalCoverage, 'status'>[] };
  events?: { event_type: string; actor: string; occurred_at: string; detail?: Record<string, unknown> }[];
}


/** Rapport (assistant interne) : chiffres calculés par le serveur ; une section absente de `sections` est INDISPONIBLE (voir `unavailable`), jamais égale à zéro. */
export interface ReportFile { format: 'json' | 'csv' | 'md' | 'xlsx'; sha256: string; verified: boolean; verification?: string; size?: number }
export interface ReportSource { api: string; filters: Record<string, unknown>; fetched_at: string; rows_read?: number; total_reported?: number | null; truncated?: boolean }
export interface SuggestedAction { type: string; status: 'DRAFT'; executes: false; count: number; route_id: string; params: Record<string, unknown>; text: string }
export interface Report {
  id: string; kind: 'daily' | 'weekly' | 'on_demand'; title: string;
  period: { label: string; start: string; end: string; timezone: string; end_exclusive?: boolean };
  filters: Record<string, unknown>; sections: Record<string, Record<string, unknown>>; sources: ReportSource[]; unavailable: { section: string; reason: string }[];
  complete: boolean; generated_at: string; files: ReportFile[]; suggested_actions?: SuggestedAction[];
}
export interface ReportSummary { id: string; kind: string; trigger: string; title: string; period_label: string; generated_at: string; complete: boolean | null; unavailable_count: number }
export interface ReportRequest { kind: 'daily' | 'weekly' | 'on_demand'; period?: 'today' | 'yesterday' | '7d' | '30d'; formats?: ReportFile['format'][]; status?: string }

/** Réception de stock : extraction → validation → exécution, chacune persistée. `raw` est le contenu du document : à afficher comme TEXTE, jamais interprété. */
export type ReceiptLineStatus = 'extracted' | 'valid' | 'pending' | 'rejected' | 'duplicate' | 'applying' | 'applied' | 'failed';
export interface ReceiptLine {
  id: string; line_no: number; line_ref: string; status: ReceiptLineStatus; reason: string | null; raw: Record<string, unknown>;
  normalized: { product_id: number; sku: string; product_name: string; warehouse_id: number; warehouse_code: string; quantity: number; kind: 'unit' | 'bulk'; serial_number?: string | null; origin: string } | null;
  attempts: number; applied_by: string | null; applied_at: string | null; effect: Record<string, unknown> | null;
}
export interface ReceiptBalance {
  lines: number; by_status: Record<string, number>; accepted: number; pending: number; rejected: number; applied: number; failed: number;
  quantities: { applied: number; accepted_not_applied: number; pending: number; rejected: number }; state: string;
}
export interface Receipt {
  id: string; receipt_ref: string; format: string; name?: string | null; owner: string; mode: 'review' | 'auto';
  state: 'extracted' | 'validated' | 'applying' | 'applied' | 'partial' | 'rejected' | 'cancelled'; created_at?: string; balance: ReceiptBalance; lines: ReceiptLine[];
  policy_snapshot?: { decision: string; reasons: string[] } | null; replayed?: boolean; validation?: { state: string; code?: string; reason?: string };
  auto?: { applied_automatically: boolean; reasons?: string[] }; execution?: { processed: { line_ref: string; status: string; reason: string | null }[]; stopped: { line_ref: string; reason: string } | null; remaining: number };
}
export interface ReceiptSummary { id: string; receipt_ref: string; owner_sub: string; source_format: string; state: string; mode: string; created_at: string; lines: number; applied: number; pending: number; rejected: number }
export interface ReceiptPolicy {
  auto_apply_enabled: boolean; allowed_roles: ('admin' | 'logistics')[]; allowed_warehouses: number[]; allowed_formats: ('json' | 'csv' | 'xlsx')[];
  max_lines: number; max_quantity_per_line: number; max_total_quantity: number; updated_by?: string | null; updated_at?: string;
}

export interface AutomationRun { id: string; automation: string; window_key: string; state: 'running' | 'done' | 'partial' | 'failed' | 'skipped'; detail?: { report_id?: string; attempts?: number; initiator?: string; message?: string; unavailable?: { section: string; reason: string }[] } | null; started_at: string; finished_at?: string | null }
export interface AutomationStatus {
  identity: { state: 'NOT_CONFIGURED' | 'CONFIGURED_UNTESTED' | 'READY' | 'UNAVAILABLE'; detail?: string | null; client_id?: string };
  scheduler: { running: boolean; tick_seconds: number; report_hour_paris: number };
  automations: { name: string; description: string; last_run: AutomationRun | null }[];
  due_windows: { automation: string; window: string }[]; runs: AutomationRun[]; sending: string;
}
export interface AutomationResult { automation: string; window?: string; state: string; reason?: string; message?: string; report_id?: string }

export interface LlmObservability {
  window_hours: number; failovers: number;
  calls: { provider: string; outcome: string; calls: number; avg_latency_ms: number | null; max_latency_ms: number; tokens_in: number; tokens_out: number; cached_tokens: number; truncated: number; usage_not_reported: number }[];
  tasks: { state: string; audience: string; n: number; steps: number }[];
}

/** Provenance exigée pour chaque photographie : le type de représentation est celui du dossier de design (instance | model | family). */
export interface ProductImageMeta { representation: 'instance' | 'model' | 'family'; alt: string; credit: string; license: string; source?: string; title?: string; description?: string; author?: string; manufacturer?: string; model?: string }
export interface UploadedImage { id: string; path: string; assetId: string; alt: string; source: string; license: string; credit: string; representation: string; isPlaceholder: boolean; width: number; height: number }
const isForm = (b: unknown): boolean => typeof FormData !== 'undefined' && b instanceof FormData;

export class ApiError extends Error {
  status: number;
  code: string;
  correlationId?: string;
  retryAfterSeconds?: number;
  constructor(status: number, code: string, message: string, correlationId?: string, retryAfterSeconds?: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.correlationId = correlationId;
    this.retryAfterSeconds = retryAfterSeconds;
  }
  get isUnauthorized() { return this.status === 401; }
  get isForbidden() { return this.status === 403; }
}

/** Réseau coupé, DNS, timeout : le résultat côté serveur est INCONNU (ne pas conclure à un refus). */
export class NetworkError extends Error {
  timedOut: boolean;
  constructor(message: string, timedOut = false) {
    super(message);
    this.name = 'NetworkError';
    this.timedOut = timedOut;
  }
}

export interface ClientOptions {
  baseUrl: string;
  getToken: () => Promise<string | null>;
  /** Appelé sur 401 ; doit renouveler la session (retourne true) ou la terminer (false). */
  onUnauthorized?: () => Promise<boolean>;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
}

const PRODUCT_FIELDS = `productId sku name category description tags priceCents currency status lifecycle condition sector nature equipmentFamily brand manufacturerRef attributes
  compatibility { equipmentModel validated source verifiedAt } images { path alt source license credit assetId representation width height isPlaceholder }
  documents { path title docType source } publishedAt archivedAt createdAt updatedAt version isSynthetic`;

const STOCK_FIELD = 'availability { quantityAvailable status }';

/** Fiche lue sans connexion (ADR-041) : mêmes champs utiles, sans disponibilité (elle exige un jeton) ni données internes. */
type PublicRead = Pick<Product, 'productId' | 'sku' | 'name' | 'category' | 'description' | 'priceCents' | 'currency' | 'attributes' | 'compatibility' | 'images' | 'documents' | 'isSynthetic'>
  & Partial<Pick<Product, 'sector' | 'nature' | 'condition' | 'equipmentFamily' | 'brand' | 'manufacturerRef'>>;
const fromPublic = (p: PublicRead): ShopProduct => ({ ...p, tags: [], status: 'ACTIVE', lifecycle: 'PUBLISHED', version: 0, publishedAt: null, archivedAt: null, createdAt: '', updatedAt: '', availability: null }) as unknown as ShopProduct;

type StockRead = Product & { availability?: { quantityAvailable: number; status: Availability['status'] } | null; compatibleProducts?: StockRead[] };

/** Même forme que GET /v1/availability : les écrans n'ont qu'un seul type de disponibilité. */
function toShopProduct({ availability, compatibleProducts, ...p }: StockRead): ShopProduct {
  return {
    ...p,
    availability: availability ? { product_id: p.productId, quantity_available: availability.quantityAvailable, status: availability.status } : null,
    ...(compatibleProducts ? { compatibleProducts: compatibleProducts.map(toShopProduct) } : {}),
  };
}

export function createApiClient(opts: ClientOptions) {
  const doFetch = opts.fetchImpl ?? fetch;
  const timeoutMs = opts.timeoutMs ?? 15000;
  let refreshing: Promise<boolean> | null = null;

  async function raw(method: string, path: string, body: unknown, headers: Record<string, string>, retried: boolean): Promise<Response> {
    const token = await opts.getToken();
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await doFetch(opts.baseUrl + path, {
        method,
        // FormData : le navigateur fixe lui-même le Content-Type (avec la frontière multipart) ; on ne le fixe jamais à la main
        headers: { Accept: 'application/json', ...(body !== undefined && !isForm(body) ? { 'Content-Type': 'application/json' } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}), ...headers },
        body: body === undefined ? undefined : isForm(body) ? (body as FormData) : JSON.stringify(body),
        signal: ctrl.signal,
      });
      if (res.status === 401 && !retried && opts.onUnauthorized) {
        refreshing ??= opts.onUnauthorized().finally(() => { refreshing = null; }); // un seul renouvellement à la fois, jamais de boucle
        if (await refreshing) return raw(method, path, body, headers, true);
      }
      return res;
    } catch (e) {
      const timedOut = (e as Error)?.name === 'AbortError';
      throw new NetworkError(timedOut ? 'Le service ne répond pas à temps' : 'Service injoignable', timedOut);
    } finally {
      clearTimeout(timer);
    }
  }

  async function request<T>(method: string, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
    const res = await raw(method, path, body, headers, false);
    const text = await res.text();
    const json = text ? safeJson(text) : null;
    if (!res.ok) throw toApiError(res, json);
    return json as T;
  }

  /** `optional` : champ dont l'échec laisse le reste de la réponse utilisable (la disponibilité quand le Stock est injoignable : null). */
  async function graphql<T>(query: string, variables: Record<string, unknown>, optional?: string): Promise<T> {
    const res = await raw('POST', '/v1/catalog/graphql', { query, variables }, {}, false);
    const text = await res.text();
    const json = text ? safeJson(text) : null;
    if (!res.ok) throw toApiError(res, json);
    const errors = (json as { errors?: { message: string; path?: (string | number)[]; extensions?: { code?: string; correlation_id?: string } }[] })?.errors;
    const partial = !!optional && !!(json as { data?: unknown })?.data && !!errors?.every((x) => x.path?.[x.path.length - 1] === optional);
    if (errors?.length && !partial) {
      const e = errors[0];
      throw new ApiError(200, e.extensions?.code ?? 'GRAPHQL_ERROR', e.message, e.extensions?.correlation_id ?? res.headers.get('x-correlation-id') ?? undefined);
    }
    return (json as { data: T }).data;
  }

  const qs = (params: Record<string, string | number | boolean | undefined>) => {
    const e = Object.entries(params).filter(([, v]) => v !== undefined && v !== '');
    return e.length ? '?' + e.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&') : '';
  };

  return {
    // ---- catalogue publié, sans connexion ----
    publicProducts: (p: { search?: string; sector?: string; category?: string; sort?: ProductSort; page?: number; pageSize?: number }): Promise<ShopProductPage> =>
      request<{ items: PublicRead[]; total: number; page: number; page_size: number }>('GET', `/v1/catalog/public/products${qs({ search: p.search, sector: p.sector, category: p.category, sort: p.sort, page: p.page, page_size: Math.min(p.pageSize ?? 12, 24) })}`)
        .then((d) => ({ items: d.items.map(fromPublic), total: d.total, page: d.page, pageSize: d.page_size })),
    publicProduct: (productId: number): Promise<ShopProduct | null> =>
      request<PublicRead>('GET', `/v1/catalog/public/products/${productId}`).then(fromPublic).catch((e: unknown) => { if (e instanceof ApiError && e.status === 404) return null; throw e; }),
    publicReferentials: () => request<Referentials>('GET', '/v1/catalog/public/referentials'),

    // ---- catalogue ----
    products: (p: { filter?: ProductFilter; sort?: ProductSort; page?: number; pageSize?: number }) =>
      graphql<{ products: ProductPage }>(
        `query($f: ProductFilter, $s: ProductSort!, $p: Int!, $n: Int!){ products(filter:$f, sort:$s, page:$p, pageSize:$n){ total page pageSize items{ ${PRODUCT_FIELDS} } } }`,
        { f: p.filter ?? null, s: p.sort ?? 'NAME_ASC', p: p.page ?? 1, n: p.pageSize ?? 20 }).then((d) => d.products),
    product: (productId: number) =>
      graphql<{ product: Product | null }>(`query($i: Int!){ product(productId:$i){ ${PRODUCT_FIELDS} } }`, { i: productId }).then((d) => d.product),
    /** Lecture de la boutique : produits ET disponibilité en une requête (un seul appel groupé au Stock pour toute la page). */
    shopProducts: (p: { filter?: ProductFilter; sort?: ProductSort; page?: number; pageSize?: number }) =>
      graphql<{ products: Omit<ShopProductPage, 'items'> & { items: StockRead[] } }>(
        `query($f: ProductFilter, $s: ProductSort!, $p: Int!, $n: Int!){ products(filter:$f, sort:$s, page:$p, pageSize:$n){ total page pageSize items{ ${PRODUCT_FIELDS} ${STOCK_FIELD} } } }`,
        { f: p.filter ?? null, s: p.sort ?? 'NAME_ASC', p: p.page ?? 1, n: p.pageSize ?? 20 }, 'availability').then((d): ShopProductPage => ({ ...d.products, items: d.products.items.map(toShopProduct) })),
    /** Fiche de la boutique : la référence, sa disponibilité et les références partageant un équipement validé. */
    shopProduct: (productId: number) =>
      graphql<{ product: StockRead | null }>(
        `query($i: Int!){ product(productId:$i){ ${PRODUCT_FIELDS} ${STOCK_FIELD} compatibleProducts { ${PRODUCT_FIELDS} ${STOCK_FIELD} } } }`,
        { i: productId }, 'availability').then((d) => (d.product ? toShopProduct(d.product) : null)),
    /** Panier et favoris : les références retenues et leur disponibilité, 100 par requête ; une référence retirée est absente de la réponse. */
    shopProductsByIds: async (productIds: number[]): Promise<ShopProduct[]> => {
      const found: ShopProduct[] = [];
      for (let i = 0; i < productIds.length; i += 100) {
        const d = await graphql<{ productsByIds: StockRead[] }>(
          `query($i: [Int!]!){ productsByIds(productIds:$i){ ${PRODUCT_FIELDS} ${STOCK_FIELD} } }`, { i: productIds.slice(i, i + 100) }, 'availability');
        found.push(...d.productsByIds.map(toShopProduct));
      }
      return found;
    },
    createProduct: (input: Record<string, unknown>) =>
      graphql<{ createProduct: Product }>(`mutation($i: CreateProductInput!){ createProduct(input:$i){ ${PRODUCT_FIELDS} } }`, { i: input }).then((d) => d.createProduct),
    updateProduct: (productId: number, input: Record<string, unknown>) =>
      graphql<{ updateProduct: Product }>(`mutation($id:Int!,$i:UpdateProductInput!){ updateProduct(productId:$id,input:$i){ ${PRODUCT_FIELDS} } }`, { id: productId, i: input }).then((d) => d.updateProduct),
    archiveProduct: (productId: number, expectedVersion: number) =>
      graphql<{ archiveProduct: Product }>(`mutation($id:Int!,$v:Int!){ archiveProduct(productId:$id, expectedVersion:$v){ ${PRODUCT_FIELDS} } }`, { id: productId, v: expectedVersion }).then((d) => d.archiveProduct),
    restoreProduct: (productId: number, expectedVersion: number) =>
      graphql<{ restoreProduct: Product }>(`mutation($id:Int!,$v:Int!){ restoreProduct(productId:$id, expectedVersion:$v){ ${PRODUCT_FIELDS} } }`, { id: productId, v: expectedVersion }).then((d) => d.restoreProduct),
    /** Photographie d'un produit (ADR-038) : envoyée APRÈS la création de la fiche ; la provenance est obligatoire. Renvoyer la même image est sans effet (idempotent). */
    uploadProductImage: (productId: number, file: Blob, meta: ProductImageMeta) => {
      const form = new FormData();
      form.append('file', file, (file as { name?: string }).name ?? 'photo.jpg');
      for (const [k, v] of Object.entries(meta)) form.append(k, v ?? '');
      return request<UploadedImage>('POST', `/v1/catalog/products/${productId}/images`, form);
    },
    removeProductImage: (productId: number, imageId: string) => request<void>('DELETE', `/v1/catalog/products/${productId}/images/${imageId}`),
    /** Secteurs, catégories et natures : données du référentiel. */
    referentials: () => request<Referentials>('GET', '/v1/catalog/referentials'),
    addReferential: (kind: 'sector' | 'category' | 'nature', body: { code: string; label: string; priority?: number }) => request<ReferentialEntry>('POST', `/v1/catalog/referentials/${kind}`, body),
    changeReferential: (kind: 'sector' | 'category' | 'nature', code: string, body: { label?: string; priority?: number; active?: boolean }) =>
      request<ReferentialEntry>('PATCH', `/v1/catalog/referentials/${kind}/${code.toLowerCase()}`, body),
    /** Bibliothèque d'images partagée (personnel du catalogue). */
    imageLibrary: (f: { sector?: string; category?: string; representation?: string; manufacturer?: string; model?: string; q?: string; page?: number; pageSize?: number } = {}) =>
      request<LibraryPage>('GET', `/v1/catalog/library${qs({ sector: f.sector, category: f.category, representation: f.representation, manufacturer: f.manufacturer, model: f.model, q: f.q, page: f.page, page_size: f.pageSize })}`),
    attachLibraryImage: (productId: number, imageId: string, replace = false) => request<LibraryImage>('POST', `/v1/catalog/products/${productId}/images/library`, { image_id: imageId, replace }),
    deleteDraftProduct: (productId: number) =>
      graphql<{ deleteDraftProduct: { productId: number; deleted: boolean } }>(`mutation($id:Int!){ deleteDraftProduct(productId:$id){ productId deleted } }`, { id: productId }).then((d) => d.deleteDraftProduct),

    // ---- disponibilité, stock ----
    availability: (ids: number[]) => request<Availability[]>('GET', `/v1/availability${qs({ product_ids: ids.join(',') })}`),
    warehouses: () => request<Warehouse[]>('GET', '/v1/warehouses'),
    stock: (p: { productId?: number; warehouseId?: number; lowOnly?: boolean; page?: number; pageSize?: number }) =>
      request<StockPage>('GET', `/v1/inventory${qs({ product_id: p.productId, warehouse_id: p.warehouseId, low_only: p.lowOnly, page: p.page, page_size: p.pageSize })}`),
    receiveStock: (body: { product_id: number; warehouse_id: number; quantity: number; reference?: string }, idempotencyKey: string) =>
      request<unknown>('POST', '/v1/inventory', body, { 'Idempotency-Key': idempotencyKey }),

    // ---- commandes ----
    /** La clé d'idempotence est OBLIGATOIRE et doit être conservée pour toute nouvelle tentative de la même commande. */
    createOrder: (items: OrderInput['items'], idempotencyKey: string, customerId?: number) =>
      request<Order>('POST', '/v1/orders', customerId === undefined ? { items } : { customer_id: customerId, items }, { 'Idempotency-Key': idempotencyKey }),
    /** Signale l'état du panier du client connecté (ADR-039) : références et quantités, jamais de prix ; liste vide = panier vidé. Le client est celui du jeton. */
    recordCartActivity: (items: OrderInput['items'], idempotencyKey: string) =>
      request<CartActivity>('POST', '/v1/carts/activity', { items }, { 'Idempotency-Key': idempotencyKey }),
    orders: (p: { status?: string; sort?: string; from?: string; to?: string; page?: number; pageSize?: number }) =>
      request<OrderPage>('GET', `/v1/orders${qs({ status: p.status, sort: p.sort, from: p.from, to: p.to, page: p.page, page_size: p.pageSize })}`),
    order: (id: number) => request<OrderDetail>('GET', `/v1/orders/${id}`),
    /** Annulation avec motif, possible tant que le livreur n'a pas pris le colis ; le paiement est remboursé (simulation) et le stock remis. */
    cancelOrder: (id: number, reasonCode: CancelInput['reason_code'], reasonText?: string) =>
      request<OrderDetail>('POST', `/v1/orders/${id}/cancel`, reasonText ? { reason_code: reasonCode, reason_text: reasonText } : { reason_code: reasonCode }),
    /** Page de paiement du fournisseur (Stripe, mode test) pour une commande en attente de paiement : la carte se saisit là-bas, jamais dans ReLoop. */
    createPaymentSession: (id: number, platform: 'web' | 'native') => request<PaymentSession>('POST', `/v1/orders/${id}/payment-session`, { platform }),
    /** Retour de la page de paiement : relit le paiement chez le fournisseur et fait avancer la commande tout de suite. */
    checkOrderPayment: (id: number) => request<OrderDetail>('POST', `/v1/orders/${id}/payment-check`),
    // ---- livraison (ADR-031) : la logistique affecte, le livreur n'agit que sur SES missions ; chaque action est rejouable (clé facultative) -----------------------------------
    deliveries: (f: { state?: string; courierId?: number; unassigned?: boolean; q?: string; page?: number; pageSize?: number } = {}) =>
      request<DeliveryPage>('GET', `/v1/deliveries${qs({ state: f.state, courier_id: f.courierId, unassigned: f.unassigned ? 'true' : undefined, q: f.q, page: f.page, page_size: f.pageSize })}`),
    delivery: (id: number) => request<DeliveryDetail>('GET', `/v1/deliveries/${id}`),
    orderTracking: (orderId: number) => request<Tracking>('GET', `/v1/orders/${orderId}/tracking`),
    deliveryPosition: (id: number) => request<Tracking>('GET', `/v1/deliveries/${id}/position`),
    reportPosition: (id: number, body: { latitude: number; longitude: number; accuracy_m?: number; simulated?: boolean }) => request<Tracking>('PUT', `/v1/deliveries/${id}/position`, body),
    deliverySuggestion: (id: number) => request<CourierSuggestion>('GET', `/v1/deliveries/${id}/suggestion`),
    deliveryAction: (id: number, action: 'ready' | 'assign' | 'reassign' | 'unassign' | 'return' | 'return/receive' | 'pickup' | 'start' | 'confirm' | 'incident', body?: Record<string, unknown>, idempotencyKey?: string) =>
      request<DeliveryDetail>('POST', `/v1/deliveries/${id}/${action}`, body ?? {}, idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {}),
    couriers: () => request<Courier[]>('GET', '/v1/couriers'),
    // ---- centre d'alertes (ADR-033) : condition (moteur) et traitement (équipe) distincts ; chaque action est rejouable ----------------------------------------------------
    alertIncidents: (f: { state?: 'open' | 'resolved'; handling?: string; type?: string; severity?: string; q?: string; page?: number; pageSize?: number } = {}) =>
      request<AlertIncidentPage>('GET', `/v1/alert-incidents${qs({ state: f.state, handling: f.handling, type: f.type, severity: f.severity, q: f.q, page: f.page, page_size: f.pageSize })}`),
    alertIncident: (id: number) => request<AlertIncidentDetail>('GET', `/v1/alert-incidents/${id}`),
    alertAction: (id: number, action: 'acknowledge' | 'assign' | 'comment' | 'defer' | 'dismiss', body?: Record<string, unknown>, idempotencyKey?: string) =>
      request<AlertIncidentDetail>('POST', `/v1/alert-incidents/${id}/${action}`, body ?? {}, idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {}),
    alertSubscriptions: () => request<AlertSubscription[]>('GET', '/v1/alert-subscriptions'),
    createAlertSubscription: (body: AlertSubscriptionInput) => request<AlertSubscription>('POST', '/v1/alert-subscriptions', body),
    setAlertSubscriptionActive: (id: number, active: boolean) => request<AlertSubscription>('PUT', `/v1/alert-subscriptions/${id}/active`, { active }),
    // ---- rapport hebdomadaire du chiffre d'affaires (ADR-035) : semaine civile Europe/Paris, révisions numérotées ; la relance enregistre une demande traitée par le pipeline ----
    weeklyReports: (f: { currentOnly?: boolean; page?: number; pageSize?: number } = {}) =>
      request<WeeklyRevenueReportPage>('GET', `/v1/reports/weekly-revenue${qs({ current_only: f.currentOnly === false ? 'false' : undefined, page: f.page, page_size: f.pageSize })}`),
    monthlyRevenue: (month: string) => request<MonthlyRevenue>('GET', `/v1/reports/monthly-revenue${qs({ month })}`),
    downloadMonthlyRevenue: async (month: string) => {
      const res = await raw('GET', `/v1/reports/monthly-revenue/file${qs({ month })}`, undefined, { Accept: '*/*' }, false);
      if (!res.ok) throw toApiError(res, safeJson(await res.text()));
      return res.blob();
    },
    weeklyReport: (id: number) => request<WeeklyRevenueReportDetail>('GET', `/v1/reports/weekly-revenue/${id}`),
    weeklyReportRequests: (limit = 20) => request<{ items: WeeklyRevenueReportRequest[] }>('GET', `/v1/reports/weekly-revenue/requests${qs({ limit })}`),
    requestWeeklyReport: (weekStart: string) => request<WeeklyRevenueReportRequest>('POST', '/v1/reports/weekly-revenue/requests', { week_start: weekStart }),
    /** Export d'une révision (le jeton part dans l'en-tête, donc pas de simple lien) ; l'empreinte SHA-256 annoncée par le serveur est renvoyée. */
    downloadWeeklyReport: async (id: number, format: 'pdf' | 'csv' | 'xlsx') => {
      const res = await raw('GET', `/v1/reports/weekly-revenue/${id}/files/${format}`, undefined, { Accept: '*/*' }, false);
      if (!res.ok) throw toApiError(res, safeJson(await res.text()));
      return { blob: await res.blob(), sha256: res.headers.get('x-content-sha256') ?? '' };
    },
    myCourier: () => request<Courier>('GET', '/v1/couriers/me'),
    setMyAvailability: (available: boolean) => request<Courier>('PUT', '/v1/couriers/me/availability', { available }),
    transitionOrder: (id: number, to: 'PREPARING' | 'SHIPPED' | 'DELIVERED') => request<Order>('POST', `/v1/orders/${id}/transitions`, { to }),
    /** « Mon compte » : la fiche de l'appelant (null si aucune) et ses préférences. */
    myProfile: (): Promise<Customer | null> => request<Customer>('GET', '/v1/customers/me').catch((e: unknown) => { if (e instanceof ApiError && e.status === 404) return null; throw e; }),
    saveMyProfile: (body: Record<string, string>) => request<Customer>('PUT', '/v1/customers/me', body),
    myPreferences: () => request<{ language: string | null; theme: string | null; updated_at: string | null }>('GET', '/v1/customers/me/preferences'),
    saveMyPreferences: (body: { language: 'fr' | 'en'; theme?: 'light' | 'dark' | 'system'; chosen_at?: string }) => request<{ language: string | null; theme: string | null; updated_at: string | null }>('PUT', '/v1/customers/me/preferences', body),
    customers: (p: { q?: string; page?: number; pageSize?: number }) =>
      request<CustomerPage>('GET', `/v1/customers${qs({ q: p.q, page: p.page, page_size: p.pageSize })}`),
    createCustomer: (body: Record<string, unknown>) => request<Customer>('POST', '/v1/customers', body),
    movements: (p: { productId?: number; warehouseId?: number; page?: number; pageSize?: number }) =>
      request<{ items: Movement[]; total: number; page: number; page_size: number }>('GET', `/v1/inventory/movements${qs({ product_id: p.productId, warehouse_id: p.warehouseId, page: p.page, page_size: p.pageSize })}`),
    reservations: (p: { orderId?: number; status?: string }) => request<Reservation[]>('GET', `/v1/inventory/reservations${qs({ order_id: p.orderId, status: p.status })}`),
    /** Readiness d'un service, relayée et authentifiée par la gateway. Une erreur 5xx signifie « service indisponible ». */
    // ---- indicateurs et alertes calculés par le pipeline (insights-service) ----
    dashboardSummary: (hours = 24) => request<DashboardSummary>('GET', `/v1/dashboard/summary${qs({ hours })}`),
    salesSeries: (p: { from?: string; to?: string }) => request<SalesPoint[]>('GET', `/v1/dashboard/sales-series${qs({ from: p.from, to: p.to })}`),
    pipelineStatus: () => request<PipelineStatus>('GET', '/v1/dashboard/pipeline'),
    alerts: (type?: AlertType) => request<LiveAlert[]>('GET', `/v1/alerts${qs({ type })}`),
    // ---- exemplaires et traçabilité (stock-service) ----
    units: (p: { productId?: number; warehouseId?: number; status?: string; page?: number; pageSize?: number }) =>
      request<UnitPage>('GET', `/v1/inventory/units${qs({ product_id: p.productId, warehouse_id: p.warehouseId, status: p.status, page: p.page, page_size: p.pageSize })}`),
    unit: (id: string) => request<UnitDetail>('GET', `/v1/inventory/units/${id}`),
    receiveUnit: (body: { product_id: number; warehouse_id: number; serial_number: string; origin?: string }) => request<UnitDetail>('POST', '/v1/inventory/units', body),
    addQualityCheck: (id: string, body: { check_type: string; result: 'PASS' | 'FAIL'; grade?: 'A' | 'B' | 'C'; notes?: string; measurements?: Record<string, unknown> }, idempotencyKey: string) =>
      request<UnitDetail>('POST', `/v1/inventory/units/${id}/quality-checks`, body, { 'Idempotency-Key': idempotencyKey }),

    // ---- réparations (repairs-service) ----
    equipmentModels: () => request<EquipmentModel[]>('GET', '/v1/repairs/equipment-models'),
    // aide à la décision (personnel) : plan d'achats sous budget et prévision de la demande
    /** `parts: 'multi'` : dossiers à plusieurs pièces (A5) — un dossier n'est compté que si toutes ses pièces sont couvertes. */
    purchasePlan: (budgetCents: number, costRatio?: number, parts?: 'single' | 'multi') => request<PurchasePlan>('GET', `/v1/repairs/recommendations/purchases${qs({ budget_cents: budgetCents, cost_ratio: costRatio, parts })}`),
    demandForecast: (weeks?: number) => request<DemandForecast>('GET', `/v1/repairs/recommendations/forecast${qs({ weeks })}`),
    repairs: (p: { status?: string; page?: number; pageSize?: number; urgency?: string; overdue?: boolean; sort?: 'created' | 'priority' }) =>
      request<RepairPage>('GET', `/v1/repairs${qs({ status: p.status, page: p.page, page_size: p.pageSize, urgency: p.urgency, overdue: p.overdue ? 'true' : undefined, sort: p.sort })}`),
    repair: (id: string) => request<RepairRequest>('GET', `/v1/repairs/${id}`),
    /** La clé d'idempotence est OBLIGATOIRE : rejouer la MÊME clé ne crée jamais de seconde demande. */
    createRepair: (body: RepairInput, idempotencyKey: string) => request<RepairRequest>('POST', '/v1/repairs', body, { 'Idempotency-Key': idempotencyKey }),
    // ---- réparateurs partenaires (B2B) et suivi de leur intervention (ADR-044) ----
    repairers: (p: { sector?: string; category?: string; availability?: string; active?: boolean; q?: string; page?: number; pageSize?: number } = {}) =>
      request<RepairerPage>('GET', `/v1/repairers${qs({ sector: p.sector, category: p.category, availability: p.availability, active: p.active === undefined ? undefined : String(p.active), q: p.q, page: p.page, page_size: p.pageSize })}`),
    repairer: (id: string) => request<Repairer>('GET', `/v1/repairers/${id}`),
    putRepairer: (id: string, body: RepairerInput) => request<Repairer>('PUT', `/v1/repairers/${id}`, body),
    setRepairerAvailability: (id: string, availability: 'AVAILABLE' | 'LIMITED' | 'UNAVAILABLE') => request<Repairer>('PUT', `/v1/repairers/${id}/availability`, { availability }),
    repairerSuggestions: (repairId: string) => request<RepairerSuggestions>('GET', `/v1/repairs/${repairId}/repairer-suggestions`),
    assignRepairer: (repairId: string, repairerId: string, note?: string) => request<RepairAssignment>('PUT', `/v1/repairs/${repairId}/assignment`, { repairer_id: repairerId, ...(note ? { note } : {}) }),
    setAssignmentStatus: (repairId: string, status: 'ACCEPTED' | 'DECLINED' | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED', note?: string) =>
      request<RepairAssignment>('PUT', `/v1/repairs/${repairId}/assignment/status`, { status, ...(note ? { note } : {}) }),
    rematchRepair: (id: string) => request<RepairRequest>('POST', `/v1/repairs/${id}/match`),
    /** Décision UTILISATEUR : c'est cet appel, et lui seul, qui réserve l'exemplaire. */
    acceptProposal: (id: string, proposalId: string, idempotencyKey: string) =>
      request<RepairRequest>('POST', `/v1/repairs/${id}/proposals/${proposalId}/accept`, undefined, { 'Idempotency-Key': idempotencyKey }),
    rejectProposal: (id: string, proposalId: string) => request<RepairRequest>('POST', `/v1/repairs/${id}/proposals/${proposalId}/reject`),
    cancelRepair: (id: string, reason?: string) => request<RepairRequest>('POST', `/v1/repairs/${id}/cancel`, reason ? { reason } : undefined),
    completeRepair: (id: string, installedOn?: string) => request<RepairRequest>('POST', `/v1/repairs/${id}/complete`, installedOn ? { installed_on: installedOn } : undefined),
    /** Recommandations de pièces (A4, V1) : éligibilité stricte d'abord ; le score est un indice de classement, pas une probabilité de compatibilité. */
    partRecommendations: (p: { context: 'repair' | 'workshop' | 'similar'; repairId?: string; productId?: number; equipmentModel?: string; category?: string; budgetCents?: number; limit?: number }) =>
      request<PartRecommendations>('GET', `/v1/recommendations${qs({ context: p.context, repair_id: p.repairId, product_id: p.productId, equipment_model: p.equipmentModel, category: p.category, budget_cents: p.budgetCents, limit: p.limit })}`),
    /** « Souvent acheté avec » : produits compatibles et en stock, classés par le modèle de paniers. */
    basketRecommendations: (productIds: number[], limit = 4) =>
      request<BasketRecommendations>('GET', `/v1/recommendations/basket?${productIds.map((i) => `product_ids=${i}`).join('&')}&limit=${limit}`),
    /** Prix du panier avec remises, calculés par orders-service avec la même règle que la commande. */
    quote: (items: { product_id: number; quantity: number }[]) =>
      request<Quote>('GET', `/v1/offers/quote?${items.map((i) => `items=${i.product_id}:${i.quantity}`).join('&')}`),
    // ---- assistant (innovations A6/A9) : l'identité vient du jeton ; la réponse du modèle n'est jamais une preuve d'autorité ----
    assistantStatus: () => request<AssistantStatus>('GET', '/v1/assistant/status'),
    /** Tâche asynchrone : 202 puis interrogation de `assistantTask`. Rejouer la MÊME clé ne relance pas le modèle. */
    assistantChat: (message: string, conversationId: string | undefined, idempotencyKey: string) =>
      request<AssistantChatAccepted>('POST', '/v1/assistant/chat', conversationId ? { message, conversation_id: conversationId } : { message }, { 'Idempotency-Key': idempotencyKey }),
    assistantTask: (taskId: string) => request<AssistantTask>('GET', `/v1/assistant/tasks/${taskId}`),
    resumeAssistantTask: (taskId: string) => request<{ task_id: string; resumed: boolean; resume_count: number }>('POST', `/v1/assistant/tasks/${taskId}/resume`),
    llmObservability: (hours = 24) => request<LlmObservability>('GET', `/v1/assistant/observability/llm?hours=${hours}`),
    cancelAssistantTask: (taskId: string) => request<{ task_id: string; state: string }>('POST', `/v1/assistant/tasks/${taskId}/cancel`),
    /** Accusé de l'interface : une action proposée n'est « exécutée » que sur cet appel. */
    ackAssistantAction: (actionId: string, state: 'executed' | 'failed' | 'cancelled', detail?: string) =>
      request<AssistantUiAction>('POST', `/v1/assistant/actions/${actionId}/ack`, detail ? { state, detail } : { state }),
    // ---- assistant CLIENT (front-office) : mêmes mécanismes, politique distincte (rôle customer seul) ; l'identité vient du jeton, jamais du corps ----
    customerAssistantStatus: () => request<{ available: boolean; state: string; limits: string[] }>('GET', '/v1/customer-assistant/status'),
    assistantConversations: () => request<{ items: { id: string; title: string; created_at: string; updated_at: string }[] }>('GET', '/v1/assistant/conversations'),
    assistantConversation: (id: string) => request<{ id: string; title: string; messages: { role: 'user' | 'assistant'; content: string; created_at: string }[] }>('GET', `/v1/assistant/conversations/${id}`),
    customerAssistantConversations: () => request<{ items: { id: string; title: string; created_at: string; updated_at: string }[] }>('GET', '/v1/customer-assistant/conversations'),
    customerAssistantConversation: (id: string) => request<{ id: string; title: string; messages: { role: 'user' | 'assistant'; content: string; created_at: string }[] }>('GET', `/v1/customer-assistant/conversations/${id}`),
    customerAssistantChat: (message: string, conversationId: string | undefined, idempotencyKey: string) =>
      request<AssistantChatAccepted>('POST', '/v1/customer-assistant/chat', conversationId ? { message, conversation_id: conversationId } : { message }, { 'Idempotency-Key': idempotencyKey }),
    customerAssistantTask: (taskId: string) => request<CustomerAssistantTask>('GET', `/v1/customer-assistant/tasks/${taskId}`),
    cancelCustomerAssistantTask: (taskId: string) => request<{ task_id: string; state: string }>('POST', `/v1/customer-assistant/tasks/${taskId}/cancel`),
    ackCustomerAssistantAction: (actionId: string, state: 'executed' | 'failed' | 'cancelled', detail?: string) =>
      request<AssistantUiAction>('POST', `/v1/customer-assistant/actions/${actionId}/ack`, detail ? { state, detail } : { state }),
    // ---- rapports de l'assistant interne : calcul déterministe côté serveur, fichiers relus avant d'être proposés ----
    automations: () => request<AutomationStatus>('GET', '/v1/assistant/automations'),
    runAutomations: () => request<{ initiator: string; results: AutomationResult[] }>('POST', '/v1/assistant/automations/run'),
    createReport: (body: ReportRequest) => request<Report>('POST', '/v1/assistant/reports', body),
    reports: (limit = 20) => request<{ items: ReportSummary[] }>('GET', `/v1/assistant/reports${qs({ limit })}`),
    report: (id: string) => request<Report>('GET', `/v1/assistant/reports/${id}`),
    /** Fichier d'un rapport (le jeton part dans l'en-tête, donc pas de simple lien) ; l'empreinte SHA-256 annoncée par le serveur est renvoyée. */
    downloadReport: async (id: string, format: ReportFile['format']) => {
      const res = await raw('GET', `/v1/assistant/reports/${id}/download${qs({ format })}`, undefined, { Accept: '*/*' }, false);
      if (!res.ok) throw toApiError(res, safeJson(await res.text()));
      return { blob: await res.blob(), sha256: res.headers.get('x-content-sha256') ?? '' };
    },
    // ---- réceptions de stock (extraction, validation, exécution) : l'application passe par le service Stock avec les droits de l'utilisateur ----
    receipts: () => request<{ items: ReceiptSummary[] }>('GET', '/v1/assistant/receipts'),
    receipt: (id: string) => request<Receipt>('GET', `/v1/assistant/receipts/${id}`),
    uploadReceipt: (body: { format: 'json' | 'csv' | 'xlsx'; content: string; encoding: 'text' | 'base64'; receipt_ref?: string; name?: string; review_only: boolean }) => request<Receipt>('POST', '/v1/assistant/receipts', body),
    applyReceipt: (id: string, lineRefs?: string[]) => request<Receipt>('POST', `/v1/assistant/receipts/${id}/apply`, lineRefs ? { line_refs: lineRefs } : undefined),
    revalidateReceipt: (id: string) => request<Receipt>('POST', `/v1/assistant/receipts/${id}/revalidate`),
    cancelReceipt: (id: string) => request<Receipt>('POST', `/v1/assistant/receipts/${id}/cancel`),
    rejectReceiptLine: (id: string, lineRef: string, reason: string) => request<Receipt>('POST', `/v1/assistant/receipts/${id}/lines/${encodeURIComponent(lineRef)}/reject`, { reason }),
    receiptPolicy: () => request<ReceiptPolicy>('GET', '/v1/assistant/receipts/policy'),
    setReceiptPolicy: (p: ReceiptPolicy) => request<ReceiptPolicy>('PUT', '/v1/assistant/receipts/policy', {
      auto_apply_enabled: p.auto_apply_enabled, allowed_roles: p.allowed_roles, allowed_warehouses: p.allowed_warehouses, allowed_formats: p.allowed_formats,
      max_lines: p.max_lines, max_quantity_per_line: p.max_quantity_per_line, max_total_quantity: p.max_total_quantity }),
    purchaseProposals: () => request<{ items: PurchaseProposal[] }>('GET', '/v1/assistant/proposals'),
    purchaseProposal: (id: string) => request<PurchaseProposal>('GET', `/v1/assistant/proposals/${id}`),
    /** `parts` : « single » (une pièce par dossier, historique) ou « multi » (toutes les pièces de chaque dossier : même calcul que le plan d'achats multi-pièces). */
    createPurchaseProposal: (budgetEur: number, idempotencyKey: string, parts: 'single' | 'multi' = 'single') =>
      request<{ proposal_id: string; status: string; version: number; content_hash: string; total_eur: number | null; lines: number; mode?: string }>('POST', '/v1/assistant/proposals', { budget_eur: budgetEur, parts }, { 'Idempotency-Key': idempotencyKey }),
    submitPurchaseProposal: (id: string) => request<PurchaseProposal>('POST', `/v1/assistant/proposals/${id}/submit`),
    /** L'approbation porte sur la version ET l'empreinte lues : si le contenu a changé, le serveur répond 409. */
    approvePurchaseProposal: (id: string, version: number, contentHash: string) => request<PurchaseProposal>('POST', `/v1/assistant/proposals/${id}/approve`, { version, content_hash: contentHash }),
    rejectPurchaseProposal: (id: string, note?: string) => request<PurchaseProposal>('POST', `/v1/assistant/proposals/${id}/reject`, note ? { note } : undefined),
    editPurchaseProposal: (id: string, removeProductIds: number[]) => request<PurchaseProposal>('PATCH', `/v1/assistant/proposals/${id}`, { remove_product_ids: removeProductIds }),
    executePurchaseProposal: (id: string, idempotencyKey: string) => request<PurchaseProposal & { note: string }>('POST', `/v1/assistant/proposals/${id}/execute`, undefined, { 'Idempotency-Key': idempotencyKey }),
    serviceHealth: (service: 'orders' | 'inventory' | 'payment' | 'catalog' | 'insights' | 'repairs') => request<{ status: string }>('GET', `/v1/health/${service}`),
    diagnostics: () => request<{ circuits: Record<string, string>; open_sagas: Record<string, unknown>[] }>('GET', '/v1/diagnostics'),
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;

function safeJson(text: string): unknown {
  try { return JSON.parse(text); } catch { return null; }
}

export function toApiError(res: Response, json: unknown): ApiError {
  const p = (json ?? {}) as { code?: string; detail?: string; title?: string; correlation_id?: string };
  const retry = res.headers.get('retry-after');
  return new ApiError(res.status, p.code ?? `HTTP_${res.status}`, p.detail ?? p.title ?? `Erreur ${res.status}`,
    p.correlation_id ?? res.headers.get('x-correlation-id') ?? undefined, retry ? Number(retry) : undefined);
}

/** Message utilisateur en français pour les erreurs courantes ; jamais de détail technique. */
export function describeError(e: unknown): string {
  if (e instanceof NetworkError) return e.timedOut ? 'Le service met trop de temps à répondre. Réessayez dans un instant.' : 'Service injoignable. Vérifiez votre connexion puis réessayez.';
  if (e instanceof ApiError) {
    switch (e.code) {
      case 'RATE_LIMITED': return `Trop de requêtes. Réessayez dans ${e.retryAfterSeconds ?? 1} s.`;
      case 'FORBIDDEN': return "Vous n'avez pas le droit d'effectuer cette action.";
      case 'UNAUTHENTICATED': return 'Votre session a expiré. Reconnectez-vous.';
      case 'CUSTOMER_NOT_LINKED': return "Aucun client commercial n'est associé à votre compte. Contactez ReLoop.";
      case 'PRODUCT_UNAVAILABLE': return "Un produit de votre panier n'est plus commandable.";
      case 'UPSTREAM_TIMEOUT': case 'UPSTREAM_UNAVAILABLE': return 'Un service est momentanément indisponible. Réessayez dans un instant.';
      case 'CONFLICT': return 'Cet élément a été modifié entre-temps. Rechargez puis réessayez.';
      default: return e.message;
    }
  }
  return 'Une erreur inattendue est survenue.';
}

export const newIdempotencyKey = (uuid: () => string) => `web-${uuid()}`;
