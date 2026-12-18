/**
 * Types de contrat partagés par les applications. `api.d.ts` est GÉNÉRÉ depuis Backend/contracts/openapi/reloop-api.v1.yaml
 * (`npm run gen:types`) : ne pas l'éditer. Les types GraphQL du catalogue reflètent Backend/contracts/graphql/catalog.graphql.
 * Aucune entité JPA ni modèle interne de service n'est partagé : seulement les contrats publics.
 */
import type { components } from './api';

type S = components['schemas'];

export type Order = S['Order'];
export type CartActivity = S['CartActivity'];
export type OrderDetail = S['OrderDetail'];
export type PaymentSession = S['PaymentSession'];
export type Delivery = S['Delivery'];
export type DeliveryStatus = S['DeliveryStatus'];
export type DeliveryPage = S['DeliveryPage'];
export type DeliveryDetail = S['DeliveryDetail'];
export type Tracking = S['Tracking'];
export type MonthlyRevenue = S['MonthlyRevenue'];
export type Courier = S['Courier'];
export type AlertIncident = S['AlertIncident'];
export type AlertIncidentPage = S['AlertIncidentPage'];
export type AlertIncidentDetail = S['AlertIncidentDetail'];
export type AlertSubscription = S['AlertSubscription'];
export type AlertSubscriptionInput = S['AlertSubscriptionInput'];
export type WeeklyRevenueReport = S['WeeklyRevenueReport'];
export type WeeklyRevenueReportPage = S['WeeklyRevenueReportPage'];
export type WeeklyRevenueReportDetail = S['WeeklyRevenueReportDetail'];
export type WeeklyRevenueReportRequest = S['WeeklyRevenueReportRequest'];
export type CourierSuggestion = S['CourierSuggestion'];
export type OrderPage = S['OrderPage'];
export type OrderStatus = S['OrderStatus'];
export type OrderInput = S['OrderInput'];
export type Shipment = S['Shipment'];
export type CancelInput = S['CancelInput'];
export type Customer = S['Customer'];
export type CustomerPage = S['CustomerPage'];
export type Warehouse = S['Warehouse'];
export type StockLine = S['StockLine'];
export type StockPage = S['StockPage'];
export type Availability = S['Availability'];
export type Reservation = S['Reservation'];
export type Problem = S['Problem'];

// --- Exemplaires et réparations (incrément 5) ---
export type Unit = S['Unit'];
export type UnitDetail = S['UnitDetail'];
export type UnitPage = S['UnitPage'];
export type QualityCheck = S['QualityCheck'];
export type UnitStatus = S['UnitStatus'];
export type RepairRequest = S['RepairRequest'];
export type Repairer = S['Repairer'];
export type RepairerInput = S['RepairerInput'];
export type RepairerPage = S['RepairerPage'];
export type RepairAssignment = S['RepairAssignment'];
export type RepairerSuggestions = S['RepairerSuggestions'];
export type RepairPage = S['RepairPage'];
export type RepairStatus = S['RepairStatus'];
export type RepairInput = S['RepairInput'];
export type Proposal = S['Proposal'];
export type EquipmentModel = S['EquipmentModel'];
export type PurchasePlan = S['PurchasePlan'];
export type DemandForecast = S['DemandForecast'];
export type PartRecommendations = S['PartRecommendations'];
export type BasketRecommendations = S['BasketRecommendations'];
export type Quote = S['Quote'];

// --- Assistant (innovations A6/A9) ---
export type AssistantStatus = S['AssistantStatus'];
export type AssistantChatAccepted = S['AssistantChatAccepted'];
export type AssistantTask = S['AssistantTask'];
export type AssistantUiAction = S['AssistantUiAction'];
/** Vue CLIENT d'une tâche de l'assistant : texte, sources, actions et limites seulement (jamais le modèle utilisé, les étapes techniques ni les résultats bruts d'outils). */
export interface CustomerAssistantTask {
  id: string;
  conversation_id: string;
  state: 'queued' | 'running' | 'awaiting_approval' | 'done' | 'partial' | 'failed' | 'cancelled' | 'interrupted';
  error: string | null;
  result: { text?: string; state?: string; sources?: Record<string, unknown>[]; actions?: AssistantUiAction[]; limits?: string[]; mode?: string } | null;
  actions: AssistantUiAction[];
}

// --- Catalogue (GraphQL) ---------------------------------------------------------------------------
/** Codes de RÉFÉRENTIEL (données administrables) : les valeurs connues sont suggérées, toute autre valeur du référentiel est valide. */
export type Category = 'PUMP' | 'ELECTRONIC_BOARD' | 'MOTOR' | 'SENSOR' | 'ACCESSORY' | (string & {});
export type Nature = 'PART' | 'MOTOR' | 'EQUIPMENT' | 'MATERIAL' | (string & {});
export type ProductStatus = 'ACTIVE' | 'INACTIVE';
export type Lifecycle = 'DRAFT' | 'PUBLISHED';
export type ProductSort = 'NAME_ASC' | 'NAME_DESC' | 'PRICE_ASC' | 'PRICE_DESC' | 'UPDATED_DESC' | 'SKU_ASC';
/** Secteur d'usage de la pièce (facultatif sur une référence ancienne : null = non renseigné). */
export type Sector = 'AUTOMOTIVE' | 'AERONAUTICS' | 'INDUSTRIAL' | (string & {});

export interface ReferentialEntry { code: string; label: string; labelEn: string; priority: number; active: boolean; productCount?: number }
export interface Referentials { sectors: ReferentialEntry[]; categories: ReferentialEntry[]; natures: ReferentialEntry[] }

/** Image de la bibliothèque partagée du catalogue. `usedBy` : identifiants des produits qui l'affichent. */
export interface LibraryImage {
  id: string; path: string; title: string; description: string; alt: string; representation: 'instance' | 'model' | 'family'; license: string; credit: string; source: string; author: string;
  sectors: string[]; categories: string[]; manufacturer: string; model: string; origin: 'seed' | 'upload'; width: number | null; height: number | null; usedBy: number[];
}
export interface LibraryPage { total: number; page: number; page_size: number; facets: { manufacturers: string[]; models: string[] }; items: LibraryImage[] }

/** Image d'une référence. `representation` : « instance » (photo de l'exemplaire), « model » (photo du modèle exact), « family » (photo ILLUSTRATIVE d'une famille de pièces : ne montre pas la pièce vendue) ; null = illustration ou non précisé. */
export interface ProductImage {
  path: string;
  alt: string | null;
  source: string | null;
  license: string | null;
  credit: string | null;
  assetId: string | null;
  representation: 'instance' | 'model' | 'family' | null;
  width: number | null;
  height: number | null;
  isPlaceholder: boolean;
}

export interface Product {
  productId: number;
  sku: string;
  name: string;
  category: Category;
  description: string;
  tags: string[];
  priceCents: number;
  currency: string;
  status: ProductStatus;
  lifecycle: Lifecycle;
  condition: 'REFURBISHED' | 'REUSED_TESTED' | 'NEW_SURPLUS' | 'USED' | null;
  sector: Sector | null;
  nature: Nature | null;
  equipmentFamily: string | null;
  brand: string | null;
  /** Référence du fabricant, si connue (distincte du SKU ReLoop). */
  manufacturerRef: string | null;
  attributes: Record<string, unknown>;
  compatibility: { equipmentModel: string; validated: boolean; source: string | null; verifiedAt: string | null }[];
  images: ProductImage[];
  documents: { path: string; title: string; docType: string | null; source: string | null }[];
  publishedAt: string | null;
  archivedAt: string | null;
  createdAt: string;
  updatedAt: string;
  version: number;
  isSynthetic: boolean;
}

/** Référence telle que la boutique la lit : disponibilité résolue par GraphQL (null = inconnue, jamais zéro) et références compatibles. */
export type ShopProduct = Product & { availability: Availability | null; compatibleProducts?: ShopProduct[] };
export interface ShopProductPage { items: ShopProduct[]; total: number; page: number; pageSize: number }

export interface ProductPage {
  items: Product[];
  total: number;
  page: number;
  pageSize: number;
}

export interface ProductFilter {
  search?: string;
  category?: Category;
  status?: ProductStatus;
  lifecycle?: Lifecycle;
  sector?: Sector;
  brand?: string;
  tag?: string;
  minPriceCents?: number;
  maxPriceCents?: number;
}
