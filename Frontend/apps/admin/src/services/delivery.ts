/** Libellés, tons et règles d'AFFICHAGE de la livraison (ADR-031). Le serveur reste seul juge des transitions : ceci ne fait que ne pas proposer d'action vouée au refus. */
import type { Delivery, DeliveryStatus } from '@reloop/shared-types';

export type Tone = 'info' | 'success' | 'warning' | 'danger' | 'neutral';

export const DELIVERY_LABEL: Record<DeliveryStatus, string> = {
  TICKET_ISSUED: 'À préparer', READY: 'Prête', ASSIGNED: 'Affectée', PICKED_UP: 'Prise en charge', IN_DELIVERY: 'En livraison', DELIVERED: 'Livrée',
  FAILED_ATTEMPT: 'Tentative échouée', RETURNING: 'Retour en cours', RETURNED: 'Retournée', CANCELLED: 'Annulée',
};

export const DELIVERY_TONE: Record<DeliveryStatus, Tone> = {
  TICKET_ISSUED: 'neutral', READY: 'info', ASSIGNED: 'info', PICKED_UP: 'warning', IN_DELIVERY: 'warning', DELIVERED: 'success', FAILED_ATTEMPT: 'danger', RETURNING: 'danger', RETURNED: 'neutral', CANCELLED: 'neutral',
};

export const DELIVERY_STATES = Object.keys(DELIVERY_LABEL) as DeliveryStatus[];

export const EVENT_LABEL: Record<string, string> = {
  READY: 'Prête à partir', ASSIGNED: 'Livreur affecté', REASSIGNED: 'Livreur réaffecté', UNASSIGNED: 'Affectation retirée', PICKED_UP: 'Colis pris en charge', IN_DELIVERY: 'Livraison commencée',
  RETRY: 'Nouvelle tentative', DELIVERED: 'Livrée', FAILED_ATTEMPT: 'Tentative échouée', RETURN_STARTED: 'Retour lancé', RETURNED: 'Colis retourné et contrôlé', CANCELLED: 'Annulée',
};

export const INCIDENT_LABEL: Record<string, string> = {
  CUSTOMER_ABSENT: 'Client absent', ADDRESS_ISSUE: "Problème d'adresse", DAMAGED_PARCEL: 'Colis abîmé', REFUSED: 'Colis refusé', OTHER: 'Autre',
};
export const INCIDENT_KINDS = Object.keys(INCIDENT_LABEL);

export const ROLE_LABEL: Record<string, string> = { logistics: 'Logistique', admin: 'Administration', courier: 'Livreur', system: 'Système', staff: 'Équipe' };

/** Actions proposées à la logistique selon l'état (le serveur refuse tout le reste). */
export function logisticsActions(d: Pick<Delivery, 'status' | 'attempts' | 'order_status'>): { ready: boolean; assign: boolean; reassign: boolean; unassign: boolean; startReturn: boolean; receiveReturn: boolean } {
  return {
    ready: d.status === 'TICKET_ISSUED' && d.order_status === 'PREPARING',
    assign: d.status === 'READY',
    reassign: d.status === 'ASSIGNED',
    unassign: d.status === 'ASSIGNED',
    startReturn: d.status === 'FAILED_ATTEMPT' || d.status === 'PICKED_UP',
    receiveReturn: d.status === 'RETURNING',
  };
}

/** Actions du livreur selon l'état de SA mission. */
export function courierActions(d: Pick<Delivery, 'status' | 'attempts'>): { pickup: boolean; start: boolean; confirm: boolean; incident: boolean; retryBlocked: boolean } {
  return {
    pickup: d.status === 'ASSIGNED',
    start: d.status === 'PICKED_UP' || (d.status === 'FAILED_ATTEMPT' && d.attempts < 3),
    confirm: d.status === 'IN_DELIVERY',
    incident: d.status === 'IN_DELIVERY',
    retryBlocked: d.status === 'FAILED_ATTEMPT' && d.attempts >= 3,
  };
}
