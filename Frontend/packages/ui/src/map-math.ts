/** Calculs de la carte de suivi (projection Web Mercator, distance), sans dépendance : testés par `apps/customer/src/services/mapMath.test.ts`. */
export interface GeoPoint { latitude: number; longitude: number }
export const TILE = 256;

/** Position en pixels dans le monde au niveau de zoom donné. */
export function project(p: GeoPoint, zoom: number): { x: number; y: number } {
  const size = TILE * 2 ** zoom;
  const lat = Math.max(-85, Math.min(85, p.latitude)) * Math.PI / 180;
  return { x: ((p.longitude + 180) / 360) * size, y: ((1 - Math.log(Math.tan(lat) + 1 / Math.cos(lat)) / Math.PI) / 2) * size };
}

/** Plus grand zoom (4 à 15) où tous les points tiennent dans le cadre, avec une marge. */
export function fitZoom(points: GeoPoint[], width: number, height: number, margin = 48): number {
  if (points.length < 2) return 13;
  for (let z = 15; z >= 4; z--) {
    const px = points.map((p) => project(p, z));
    const dx = Math.max(...px.map((q) => q.x)) - Math.min(...px.map((q) => q.x));
    const dy = Math.max(...px.map((q) => q.y)) - Math.min(...px.map((q) => q.y));
    if (dx <= width - 2 * margin && dy <= height - 2 * margin) return z;
  }
  return 4;
}

/** Distance à vol d'oiseau en kilomètres (haversine). */
export function distanceKm(a: GeoPoint, b: GeoPoint): number {
  const rad = Math.PI / 180;
  const h = Math.sin(((b.latitude - a.latitude) * rad) / 2) ** 2
    + Math.cos(a.latitude * rad) * Math.cos(b.latitude * rad) * Math.sin(((b.longitude - a.longitude) * rad) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
}

/** Trajet de DÉMONSTRATION : départ à quelques kilomètres de la destination, `steps` points jusqu'à elle. */
export function demoRoute(destination: GeoPoint, steps = 20): GeoPoint[] {
  const start = { latitude: destination.latitude + 0.035, longitude: destination.longitude - 0.055 };
  return Array.from({ length: steps }, (_, i) => {
    const k = (i + 1) / steps;
    return { latitude: start.latitude + (destination.latitude - start.latitude) * k, longitude: start.longitude + (destination.longitude - start.longitude) * k };
  });
}

/** Vitesse moyenne retenue pour l'ESTIMATION d'arrivée en ville (vélo-cargo ou utilitaire léger, feux et arrêts compris). Une estimation, jamais un engagement. */
export const ETA_SPEED_KMH = 25;

/** Minutes restantes estimées à vol d'oiseau (au moins 1). */
export const etaMinutes = (km: number, speedKmh = ETA_SPEED_KMH): number => Math.max(1, Math.round((km / speedKmh) * 60));

/** Heure d'arrivée estimée (HH:MM) à partir de maintenant. */
export function etaClock(minutes: number, now = new Date()): string {
  const d = new Date(now.getTime() + minutes * 60_000);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

/** Ce que le client lit selon l'état de la livraison : préparation, livreur affecté, colis pris en charge, en route. */
export function deliveryPhase(state?: string | null, courierName?: string | null): { key: 'preparing' | 'assigned' | 'onTheWay' | 'delivered' | 'other'; text: string } {
  switch (state) {
    case 'ISSUED': return { key: 'preparing', text: 'Votre commande est en préparation. Aucun livreur n\'est encore affecté : seule votre destination est affichée.' };
    case 'READY': return { key: 'preparing', text: 'Votre colis est prêt à partir. Un livreur va être affecté.' };
    case 'ASSIGNED': return { key: 'assigned', text: `${courierName ?? 'Un livreur'} est affecté à votre livraison et va prendre le colis.` };
    case 'PICKED_UP': case 'IN_DELIVERY': return { key: 'onTheWay', text: `${courierName ?? 'Le livreur'} a votre colis et se rapproche.` };
    case 'DELIVERED': return { key: 'delivered', text: 'Votre colis a été livré.' };
    default: return { key: 'other', text: 'Suivi de votre livraison.' };
  }
}
