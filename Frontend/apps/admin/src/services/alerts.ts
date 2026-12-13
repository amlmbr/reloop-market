/** Libellés et règles d'AFFICHAGE du centre d'alertes (ADR-033) : fonctions pures, sans réseau. Le serveur reste seul juge des droits et des transitions. */
export type Tone = 'info' | 'success' | 'warning' | 'danger' | 'neutral';

export const TYPES = ['LOW_STOCK', 'WAREHOUSE_SATURATION', 'PAYMENT_FAILURE', 'ORDER_SPIKE', 'CART_ABANDONED'] as const;
export const TYPE_LABEL: Record<string, string> = { LOW_STOCK: 'Stock bas', WAREHOUSE_SATURATION: "Saturation d'entrepôt", PAYMENT_FAILURE: 'Échecs de paiement', ORDER_SPIKE: 'Pic de commandes', CART_ABANDONED: 'Panier abandonné' };

export const SEVERITY_LABEL: Record<'INFO' | 'WARNING' | 'CRITICAL', string> = { INFO: 'Information', WARNING: 'Avertissement', CRITICAL: 'Critique' };
export const SEVERITY_TONE: Record<'INFO' | 'WARNING' | 'CRITICAL', Tone> = { INFO: 'info', WARNING: 'warning', CRITICAL: 'danger' };

export const HANDLING_STATES = ['UNACKNOWLEDGED', 'ACKNOWLEDGED', 'ASSIGNED', 'DEFERRED'] as const;
export const HANDLING_LABEL: Record<'UNACKNOWLEDGED' | 'ACKNOWLEDGED' | 'ASSIGNED' | 'DEFERRED', string> = { UNACKNOWLEDGED: 'Non acquittée', ACKNOWLEDGED: 'Acquittée', ASSIGNED: 'Affectée', DEFERRED: 'Différée' };

export const TEAMS = ['logistics', 'admin', 'catalog_manager', 'analyst', 'sales'] as const;
export const TEAM_LABEL: Record<string, string> = { logistics: 'Logistique', admin: 'Administration', catalog_manager: 'Catalogue', analyst: 'Analyse', sales: 'Commercial' };

export const EVENT_LABEL: Record<string, string> = {
  OPENED: 'Condition apparue : incident ouvert', OCCURRENCE: 'Nouvelle occurrence', SEVERITY_CHANGED: 'Sévérité modifiée par le moteur', ACKNOWLEDGED: 'Acquittée', ASSIGNED: 'Affectée',
  COMMENTED: 'Commentaire', DEFERRED: 'Traitement différé', DISMISSED: 'Écartée (dérogation)', RESOLVED: 'Condition résolue par le moteur', REMINDER: 'Rappel envoyé',
};

/** Reports proposés (7 jours au plus : limite du serveur). */
export const deferOptions = (): { hours: number; label: string }[] => [{ hours: 1, label: '1 heure' }, { hours: 4, label: '4 heures' }, { hours: 24, label: '1 jour' }, { hours: 72, label: '3 jours' }];

/** « il y a 5 min » : fraîcheur lisible d'un instant ISO ; `now` injectable pour les tests. */
export function freshness(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return 'jamais';
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  if (!Number.isFinite(s)) return 'date inconnue';
  if (s < 60) return "à l'instant";
  if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
  return `il y a ${Math.floor(s / 86400)} j`;
}

/** Lien de l'écran de l'objet concerné ; null quand l'objet est inconnu (aucun lien inventé). */
export function relatedRoute(r: { kind: string; product_id?: number; warehouse_id?: number } | null | undefined): { href: string; label: string } | null {
  if (!r) return null;
  if (r.kind === 'stock') return { href: '/logistics', label: 'Ouvrir le stock (logistique)' };
  if (r.kind === 'warehouse') return { href: '/logistics', label: 'Ouvrir les entrepôts' };
  if (r.kind === 'orders') return { href: '/orders', label: 'Ouvrir les commandes' };
  return null;
}
