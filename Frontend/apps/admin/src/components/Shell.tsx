/** Coque du back-office : configuration unique du menu (barre latérale, rail, barre inférieure, tiroir), porte d'accès par rôle et en-têtes de page. */
import React from 'react';
import { Platform, Pressable, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { router, usePathname } from 'expo-router';
import { useAuth } from '@reloop/auth';
import { Badge, Button, EmptyState, ResponsiveAppShell, Screen, SignInPanel, Text, confirmLeave, useAccountLanguage, type NavItem } from '@reloop/ui';
import { useApi } from '../api/ApiProvider';
import { colors, radii, shadows, spacing, zIndex } from '@reloop/design-tokens';
import { can, isCourier, isInternal, roleLabel, type Action } from '../contexte/permissions';
import { useLiveAlerts } from '../services/queries';

/**
 * UNE configuration de navigation pour la barre latérale, le rail, la barre inférieure et le tiroir. Barre inférieure (5) : Vue, Commandes, Catalogue, Stock, Santé.
 * Une extension non développée resterait visible MAIS annoncée « Non disponible » (champ `note`) : son écran dirait honnêtement pourquoi.
 */
export const NAV: NavItem[] = [
  { id: 'overview', group: 'Opérations', href: '/', label: "Vue d'ensemble", shortLabel: 'Vue', icon: 'speedometer-outline', testID: 'nav-overview', bottom: true },
  { id: 'orders', group: 'Opérations', href: '/orders', label: 'Commandes', icon: 'receipt-outline', testID: 'nav-orders', bottom: true },
  { id: 'catalog', group: 'Opérations', href: '/catalog', label: 'Catalogue', icon: 'pricetags-outline', testID: 'nav-catalog', bottom: true },
  { id: 'logistics', group: 'Opérations', href: '/logistics', label: 'Logistique', shortLabel: 'Stock', icon: 'cube-outline', testID: 'nav-logistics', bottom: true },
  { id: 'observability', group: 'Opérations', href: '/observability', label: 'Observabilité', shortLabel: 'Santé', icon: 'pulse-outline', testID: 'nav-observability', bottom: true },
  { id: 'alerts', group: 'Opérations', href: '/alerts', label: 'Alertes', icon: 'notifications-outline', testID: 'nav-alerts', secondary: true },
  { id: 'deliveries', group: 'Opérations', href: '/deliveries', label: 'Livraisons', icon: 'bicycle-outline', testID: 'nav-deliveries', secondary: true },
  { id: 'repairs', group: 'Pilotage', href: '/repairs', label: 'Réparations', icon: 'construct-outline', testID: 'nav-repairs', secondary: true },
  { id: 'repairers', group: 'Pilotage', href: '/repairers', label: 'Réparateurs', icon: 'people-outline', testID: 'nav-repairers', secondary: true },
  { id: 'procurement', group: 'Pilotage', href: '/procurement', label: 'Approvisionnements', icon: 'cart-outline', testID: 'nav-procurement', secondary: true },
  { id: 'receipts', group: 'Pilotage', href: '/receipts', label: 'Réceptions', icon: 'download-outline', testID: 'nav-receipts', secondary: true },
  { id: 'reports', group: 'Pilotage', href: '/reports', label: 'Rapports', icon: 'document-text-outline', testID: 'nav-reports', secondary: true },
  { id: 'assistant', group: 'Pilotage', href: '/assistant', label: 'Assistant', icon: 'sparkles-outline', testID: 'nav-assistant', secondary: true },
  { id: 'settings', group: 'Pilotage', href: '/settings', label: 'Réglages', icon: 'settings-outline', testID: 'nav-settings', secondary: true },
];

/** Le livreur n'a qu'un écran : ses missions (téléphone : barre inférieure à un seul onglet). */
export const COURIER_NAV: NavItem[] = [
  { id: 'courier', group: 'Livraison', href: '/courier', label: 'Mes livraisons', shortLabel: 'Missions', icon: 'bicycle-outline', testID: 'nav-courier', bottom: true },
];

const TITLE: [RegExp, string][] = [
  [/^\/alerts/, 'Alertes'], [/^\/deliveries/, 'Livraisons'], [/^\/courier/, 'Mes livraisons'],
  [/^\/$/, "Vue d'ensemble"], [/^\/orders/, 'Commandes'], [/^\/catalog/, 'Catalogue'], [/^\/logistics/, 'Logistique'], [/^\/observability/, 'Observabilité'],
  [/^\/repairs/, 'Réparations'], [/^\/repairers/, 'Réparateurs'], [/^\/procurement/, 'Approvisionnements'], [/^\/receipts/, 'Réceptions'], [/^\/reports/, 'Rapports'], [/^\/assistant/, 'Assistant'], [/^\/settings/, 'Réglages'],
];

/** Droit de LECTURE nécessaire pour proposer une rubrique (une rubrique absente de cette liste est proposée à tout rôle interne). L'affichage seulement : le serveur vérifie chaque appel. */
const NAV_RIGHTS: Record<string, Action[]> = {
  orders: ['orders.read'], catalog: ['catalog.read'], logistics: ['stock.read', 'warehouses.read'], alerts: ['alerts.read'], deliveries: ['deliveries.read'],
  repairs: ['repairs.read'], repairers: ['repairers.read'], procurement: ['proposals.read'], receipts: ['receipts.read'],
};
export const navFor = (roles: string[] | undefined): NavItem[] => NAV.filter((i) => !NAV_RIGHTS[i.id] || NAV_RIGHTS[i.id].some((a) => can(roles, a)));

/** Coque du back-office : même identité que la boutique, densité adaptée au travail quotidien ; session, alertes et déconnexion. */
export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { user, signOut } = useAuth();
  const live = useLiveAlerts();
  const api = useApi();
  useAccountLanguage(!!user, () => api.myPreferences(), (body) => api.saveMyPreferences(body));
  const count = live.data?.items.length ?? 0;
  const roles = user?.roles.map((r) => roleLabel[r] ?? r).join(', ') || 'Aucun rôle';
  const courierOnly = isCourier(user?.roles) && !isInternal(user?.roles);
  React.useEffect(() => { if (courierOnly && !path.startsWith('/courier')) router.replace('/courier' as never); }, [courierOnly, path]);   // le livreur n'a pas d'autre écran
  return (
    <ResponsiveAppShell
      brand={{ name: 'ReLoop Market', tagline: 'Espace atelier' }}
      items={courierOnly ? COURIER_NAV : navFor(user?.roles)}
      pathname={path}
      title={TITLE.find(([re]) => re.test(path))?.[1] ?? 'Back-office'}
      onNavigate={(href) => void confirmLeave().then((ok) => { if (ok) router.navigate(href as never); })}
      user={user ? { name: user.username ?? 'Utilisateur', detail: roles } : null}
      onSignOut={() => void signOut()}
      signOutTestID="signout" userTestID="session-user"
      search={{ placeholder: 'Rechercher une référence', testID: 'topbar-search', onSubmit: (q) => router.navigate((q ? { pathname: '/catalog', params: { q } } : '/catalog') as never) }}
      alerts={{ count, testID: 'topbar-alerts', label: live.isError ? 'Alertes en direct indisponibles' : count > 0 ? `${count} alerte${count > 1 ? 's' : ''} active${count > 1 ? 's' : ''}` : 'Aucune alerte active', onPress: () => router.navigate((can(user?.roles, 'alerts.read') ? '/alerts' : '/') as never) }}
    >
      {children}
      {courierOnly ? null : <AssistantFab roles={user?.roles} />}
    </ResponsiveAppShell>
  );
}


/** Bouton flottant « Assistant » (back-office) : toujours visible pour les rôles qui peuvent l'utiliser ; ouvre la page de l'assistant, où l'on pose une question et lit la réponse. */
function AssistantFab({ roles }: { roles: string[] | undefined }) {
  const path = usePathname();
  if (!can(roles, 'assistant.use') || path.startsWith('/assistant')) return null;
  return (
    <Pressable testID="assistant-fab" accessibilityRole="button" accessibilityLabel="Ouvrir l'assistant ReLoop" onPress={() => router.navigate('/assistant' as never)}
      style={({ pressed }) => ({ position: (Platform.OS === 'web' ? 'fixed' : 'absolute') as 'absolute', right: spacing.lg, bottom: spacing.lg + 64, zIndex: zIndex.bar + 1, flexDirection: 'row', alignItems: 'center', gap: spacing.sm,
        minHeight: 48, paddingHorizontal: spacing.lg, borderRadius: radii.pill, backgroundColor: colors.accent, opacity: pressed ? 0.9 : 1, ...shadows.raised })}>
      <Ionicons name="sparkles" size={20} color={colors.onAccent} />
      <Text style={{ color: colors.onAccent, fontWeight: '700' }}>Assistant</Text>
    </Pressable>
  );
}

/** Contrôle d'accès de la coque : session requise, puis un rôle interne. Le serveur revérifie de toute façon chaque appel. */
export function Gate({ children }: { children: React.ReactNode }) {
  const { status, user, signIn, signOut, error } = useAuth();
  if (status === 'loading') return <Screen><EmptyState testID="auth-loading" title="Chargement de votre session…" /></Screen>;
  if (status === 'signedOut') {
    return (
      <SignInPanel title="Back-office ReLoop Market" brand={{ name: 'ReLoop Market', tagline: 'Espace atelier' }}
        hint={`Accès réservé à l'équipe interne. La connexion est hébergée par Keycloak : l'application ne voit jamais votre mot de passe.${error ? `\n${error}` : ''}`}
        error={error ?? null} onSignIn={() => void signIn()} />
    );
  }
  if (!isInternal(user?.roles) && !isCourier(user?.roles)) {
    return (
      <Screen>
        <EmptyState testID="forbidden-gate" title="Accès refusé" hint="Votre compte n'a aucun rôle du back-office (administrateur, catalogue, analyste, logistique, commercial, livreur)."
          action={<Button label="Se déconnecter" variant="secondary" onPress={() => void signOut()} />} />
      </Screen>
    );
  }
  return <Shell>{children}</Shell>;
}

export function PageHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: React.ReactNode }) {
  return (
    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: spacing.md, flexWrap: 'wrap' }}>
      <View style={{ gap: spacing.xs, flexShrink: 1 }}>
        <Text variant="title" testID="page-title">{title}</Text>
        {subtitle ? <Text muted>{subtitle}</Text> : null}
      </View>
      {right}
    </View>
  );
}

/** Droit absent : message explicite (le serveur refuserait de toute façon). */
export function NoRight({ what }: { what: string }) {
  return <View testID="no-right" style={{ padding: spacing.lg, borderRadius: radii.md, backgroundColor: colors.surfaceAlt, gap: spacing.xs }}><Badge label="Droit insuffisant" tone="neutral" /><Text muted>{what}</Text></View>;
}
