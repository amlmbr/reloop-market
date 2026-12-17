/** Configuration UNIQUE de la navigation de la boutique (barre latérale, rail, barre inférieure, tiroir) et titres de routes. */
import type { NavItem } from '@reloop/ui';

/**
 * UNE configuration de navigation pour la barre latérale (bureau), le rail (tablette), la barre inférieure et le tiroir (téléphone).
 * Barre inférieure : Boutique, Favoris, Panier (badge réel), Mes réparations, Profil. Le catalogue complet et « Mes commandes » sont dans le tiroir
 * (et la recherche de la boutique / de la barre du haut).
 */
export function customerNav(cartCount: number, favoriteCount: number): NavItem[] {
  return [
    { id: 'home', group: 'Boutique', href: '/', label: 'Boutique', icon: 'storefront-outline', testID: 'tab-home', bottom: true },
    { id: 'catalog', group: 'Boutique', href: '/catalog', label: 'Catalogue', icon: 'search-outline', testID: 'tab-catalog' },
    { id: 'favorites', group: 'Boutique', href: '/favorites', label: 'Favoris', icon: 'heart-outline', testID: 'tab-favorites', bottom: true, badge: favoriteCount },
    { id: 'cart', group: 'Boutique', href: '/cart', label: 'Panier', icon: 'cart-outline', testID: 'tab-cart', bottom: true, badge: cartCount },
    { id: 'dashboard', group: 'Mon espace', href: '/dashboard', label: 'Mon espace', icon: 'grid-outline', testID: 'tab-dashboard' },
    { id: 'orders', group: 'Mon espace', href: '/orders', label: 'Mes commandes', shortLabel: 'Commandes', icon: 'receipt-outline', testID: 'tab-orders' },
    { id: 'repairs', group: 'Mon espace', href: '/repairs', label: 'Mes réparations', shortLabel: 'Réparations', icon: 'construct-outline', testID: 'tab-repairs', bottom: true },
    { id: 'account', group: 'Compte', href: '/account', label: 'Profil', icon: 'person-outline', testID: 'tab-account', bottom: true, secondary: true },
    { id: 'help', group: 'Compte', href: '/help', label: 'Aide', icon: 'help-circle-outline', testID: 'tab-help', secondary: true },
  ];
}

const TITLES: [RegExp, string, boolean][] = [
  [/^\/$/, 'Boutique', false],
  [/^\/catalog/, 'Catalogue', false],
  [/^\/favorites/, 'Favoris', false],
  [/^\/cart/, 'Panier', false],
  [/^\/dashboard/, 'Mon espace', false],
  [/^\/orders/, 'Mes commandes', false],
  [/^\/account/, 'Profil', false],
  [/^\/help/, 'Aide', false],
  [/^\/about/, 'Fonctionnement', true],
  [/^\/privacy/, 'Confidentialité', true],
  [/^\/terms/, 'Conditions', true],
  [/^\/credits/, 'Crédits des médias', true],
  [/^\/repairs\/.+/, 'Demande de réparation', true],
  [/^\/repairs/, 'Mes réparations', false],
  [/^\/product\//, 'Fiche produit', true],
  [/^\/checkout/, 'Commande', true],
  [/^\/order\//, 'Suivi de commande', true],
];

export function routeInfo(pathname: string): { title: string; child: boolean } {
  const hit = TITLES.find(([re]) => re.test(pathname));
  return hit ? { title: hit[1], child: hit[2] } : { title: 'ReLoop Market', child: false };
}
