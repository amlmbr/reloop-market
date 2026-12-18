/**
 * Droits d'AFFICHAGE du back-office, alignés sur la matrice des services (docs/architecture/authentication.md).
 * Ils servent uniquement à ne pas proposer d'action vouée au refus : masquer un bouton n'est PAS un contrôle de sécurité,
 * chaque service revérifie le jeton et les droits (un refus du serveur est affiché tel quel).
 */
export const INTERNAL_ROLES = ['admin', 'catalog_manager', 'analyst', 'logistics', 'sales'] as const;
/** Le livreur n'est PAS du personnel du back-office : il n'accède qu'à son espace « Mes livraisons » (la coque lui masque tout le reste). */
export const isCourier = (roles: string[] | undefined) => !!roles?.includes('courier');

export type Action =
  | 'orders.read' | 'orders.create' | 'orders.transition'
  | 'customers.read'
  | 'catalog.read' | 'catalog.write'
  | 'warehouses.read' | 'stock.read' | 'stock.receive' | 'movements.read' | 'reservations.read'
  | 'diagnostics.read' | 'insights.read'
  | 'assistant.use' | 'reports.use' | 'automations.read' | 'automations.run' | 'receipts.read' | 'receipts.write' | 'receipts.policy' | 'proposals.read' | 'proposals.prepare' | 'proposals.approve'
  | 'deliveries.read' | 'deliveries.write' | 'couriers.admin' | 'courier.work' | 'alerts.read' | 'alerts.subscriptions' | 'revenue.read' | 'revenue.run'
  | 'units.read' | 'units.write' | 'repairs.read' | 'repairs.decide' | 'repairs.complete' | 'recommendations.read' | 'repairers.read' | 'repairers.write';

const RULES: Record<Action, string[]> = {
  'orders.read': ['admin', 'analyst', 'logistics', 'sales'],
  'orders.create': ['admin', 'sales'],
  'orders.transition': ['admin', 'logistics'],
  'customers.read': ['admin', 'sales', 'analyst'],
  'insights.read': ['admin', 'catalog_manager', 'analyst', 'logistics'],
  'assistant.use': ['admin', 'catalog_manager', 'analyst', 'logistics', 'sales'],
  'automations.read': ['admin', 'analyst'],
  'automations.run': ['admin'],
  'reports.use': ['admin', 'catalog_manager', 'analyst', 'logistics', 'sales'],
  'receipts.read': ['admin', 'logistics', 'analyst'],
  'receipts.write': ['admin', 'logistics'],
  'receipts.policy': ['admin'],
  'proposals.read': ['admin', 'sales', 'logistics', 'analyst'],
  'proposals.prepare': ['admin', 'sales', 'logistics'],
  'proposals.approve': ['admin'],
  'units.read': ['admin', 'catalog_manager', 'analyst', 'logistics'],
  'units.write': ['admin', 'logistics'],
  'repairs.read': ['admin', 'sales', 'logistics', 'analyst'],
  'recommendations.read': ['admin', 'sales', 'logistics', 'analyst'],
  'repairs.decide': ['admin', 'sales'],
  'repairs.complete': ['admin', 'logistics'],
  'repairers.read': ['admin', 'sales', 'logistics', 'analyst'],     // annuaire des réparateurs partenaires (B2B)
  'repairers.write': ['admin', 'sales'],                           // tenir l'annuaire, contacter un réparateur, enregistrer son avancement
  'catalog.read': ['admin', 'catalog_manager', 'analyst', 'logistics', 'sales'],
  'catalog.write': ['admin', 'catalog_manager'],
  'warehouses.read': ['admin', 'analyst', 'logistics'],
  'stock.read': ['admin', 'catalog_manager', 'analyst', 'logistics'],
  'stock.receive': ['admin', 'logistics'],
  'movements.read': ['admin', 'analyst', 'logistics'],
  'reservations.read': ['admin', 'analyst', 'logistics'],
  'diagnostics.read': ['admin'],
  'deliveries.read': ['admin', 'logistics', 'analyst'],
  'deliveries.write': ['admin', 'logistics'],
  'couriers.admin': ['admin'],
  'courier.work': ['courier'],
  'alerts.read': ['admin', 'logistics', 'analyst'],        // le traitement dépend du type : l'API renvoie `can_handle` pour chaque incident
  'alerts.subscriptions': ['admin'],
  'revenue.read': ['admin', 'analyst'],      // rapport hebdomadaire du chiffre d'affaires : lecture et téléchargement
  'revenue.run': ['admin'],                  // relance d'une semaine terminée
};

export const can = (roles: string[] | undefined, action: Action) => !!roles?.some((r) => RULES[action].includes(r));
export const isInternal = (roles: string[] | undefined) => !!roles?.some((r) => (INTERNAL_ROLES as readonly string[]).includes(r));

export const roleLabel: Record<string, string> = {
  admin: 'Administrateur', catalog_manager: 'Responsable catalogue', analyst: 'Analyste', logistics: 'Logistique', sales: 'Commercial',
  customer: 'Client', service_account: 'Compte technique', courier: 'Livreur',
};
