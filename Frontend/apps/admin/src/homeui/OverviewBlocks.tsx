/**
 * Blocs de la vue d'ensemble de l'atelier (maquette jade) : sélecteur de période, indicateur, « À traiter », dossiers récents, barre de fraîcheur.
 * Chaque bloc distingue ses états (chargement, indisponible, droit absent, période sans données, zéro, données : voir `classifyBlock`) et ne montre que des valeurs lues dans les API.
 * Animations : les cartes arrivent UNE fois après le premier chargement (`Arrive`) ; ensuite, ni un changement de période ni une actualisation en arrière-plan ne les rejouent.
 */
import React from 'react';
import { Pressable, View, useWindowDimensions } from 'react-native';
import { router } from 'expo-router';
import Animated, { FadeInDown, useReducedMotion } from 'react-native-reanimated';
import { Ionicons } from '@expo/vector-icons';
import { Badge, Button, Card, CountUp, DeltaPill, RepairStatusBadge, Skeleton, Text, formatDateTime, t } from '@reloop/ui';
import { categoryLabel, colors, motion, radii, spacing, typography, displayLocale } from '@reloop/design-tokens';
import { PERIODS, shortId, type BlockState, type RepairLite, type TodoItem, type TodoSource } from '../services/overview';

type IconName = keyof typeof Ionicons.glyphMap;
const go = (href: { pathname: string; params?: Record<string, string> }) => router.navigate(href as never);

/** Arrivée d'une carte : fondu + léger glissement, décalés de 60 ms, joués UNE fois (la carte n'est montée qu'après le premier chargement). Supprimée si le mouvement est réduit. */
export function Arrive({ index = 0, children, style, testID }: { index?: number; children: React.ReactNode; style?: object; testID?: string }) {
  const reduce = useReducedMotion();
  return <Animated.View testID={testID} entering={reduce ? undefined : FadeInDown.delay(index * 60).duration(motion.panel)} style={style}>{children}</Animated.View>;
}

/** Squelette affiché avant le premier chargement : même emprise que les cartes pour que rien ne saute à l'arrivée. */
export function OverviewSkeleton() {
  return (
    <View testID="overview-loading" accessibilityRole="progressbar" accessibilityLabel={t("Chargement de la vue d'ensemble")} style={{ gap: spacing.md }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
        {[0, 1, 2, 3].map((i) => <Card key={i} style={{ flexGrow: 1, flexBasis: 230, minHeight: 112, gap: spacing.sm }}><Skeleton width="50%" height={14} /><Skeleton width="35%" height={30} /><Skeleton height={10} /></Card>)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
        <Card style={{ flexGrow: 3, flexBasis: 480, minHeight: 330 }}><Skeleton width="40%" height={18} /><Skeleton height={240} style={{ marginTop: spacing.md }} /></Card>
        <Card style={{ flexGrow: 1, flexBasis: 320, minHeight: 330 }}><Skeleton width="30%" height={18} /><Skeleton height={64} style={{ marginTop: spacing.md }} /><Skeleton height={64} style={{ marginTop: spacing.sm }} /></Card>
      </View>
    </View>
  );
}

// ---- période -------------------------------------------------------------------------------------------------------------------
export function PeriodSwitch({ hours, onChange, fill }: { hours: number; onChange: (h: number) => void; fill?: boolean }) {
  return (
    <View accessibilityRole="toolbar" accessibilityLabel={t('Période')} testID="period-switch"
      style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.xs, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: radii.lg, padding: spacing.xs, alignSelf: fill ? 'stretch' : 'flex-start' }}>
      <View style={{ paddingHorizontal: fill ? spacing.xs : spacing.sm }}><Ionicons name="calendar-outline" size={18} color={colors.inkMuted} /></View>
      {PERIODS.map((p) => <Button key={p.h} testID={`period-${p.h}`} label={p.label} variant={hours === p.h ? 'primary' : 'ghost'} onPress={() => onChange(p.h)} style={{ minHeight: 40, paddingHorizontal: fill ? spacing.xs : spacing.md, flex: fill ? 1 : undefined }} />)}
    </View>
  );
}

/**
 * Barre de fraîcheur : source, heure de lecture, bornes de la période, rythme d'actualisation, et état d'une actualisation en cours (annoncé sans bruit).
 * `compact` (téléphone) : une ligne « Fraîcheur : lu à HH:MM » et le détail replié derrière un bouton, pour ne pas repousser les indicateurs hors de l'écran.
 */
export function FreshnessBar({ readAt, periodText, refreshing, partial, compact }: { readAt?: string; periodText: string; refreshing: boolean; partial?: boolean; compact?: boolean }) {
  const [open, setOpen] = React.useState(false);
  const full = `Fraîcheur : lu dans les API ${readAt ? `le ${formatDateTime(readAt)}` : '…'} · période ${periodText} (Europe/Paris) · actualisation automatique toutes les 30 s. Alertes en direct et pipeline : projections du traitement temps réel, toutes les 10 s.${partial ? ' Données PARTIELLES : la limite de lecture est atteinte, les totaux sont des minorants.' : ''}`;
  const time = readAt ? new Intl.DateTimeFormat(displayLocale(), { timeZone: 'Europe/Paris', hour: '2-digit', minute: '2-digit' }).format(new Date(readAt)) : '…';
  return (
    <View testID="freshness" style={{ gap: 2 }}>
      {compact ? (
        <>
          <Pressable testID="freshness-toggle" accessibilityRole="button" accessibilityLabel={t(`Fraîcheur : lu à ${time}. ${open ? 'Masquer' : 'Afficher'} le détail`)} aria-expanded={open} onPress={() => setOpen((o) => !o)}
            style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.xs, minHeight: 36 }}>
            <Text variant="caption" muted>Fraîcheur : lu à {time} · Europe/Paris{partial ? ' · PARTIEL' : ''}</Text>
            <Ionicons name={open ? 'chevron-up' : 'chevron-down'} size={14} color={colors.inkMuted} />
          </Pressable>
          {open ? <Text variant="caption" muted testID="freshness-details">{full}</Text> : null}
        </>
      ) : <Text variant="caption" muted>{full}</Text>}
      <Text variant="caption" accessibilityLiveRegion="polite" testID="refreshing" style={{ color: colors.accentStrong, minHeight: compact ? 0 : 16 }}>{refreshing ? 'Actualisation en cours…' : ''}</Text>
    </View>
  );
}

// ---- indicateur ----------------------------------------------------------------------------------------------------------------------
export interface KpiProps {
  id: string; icon: IconName; label: string; state: BlockState; value: number | null; display: (n: number) => string;
  /** Variation vs période précédente (null = non calculable). */ change?: number | null; changeText?: string; inverse?: boolean;
  caption?: string; emptyText?: string; zeroText?: string; unavailableWhy?: string; deniedText?: string; onRetry?: () => void;
  href?: { pathname: string; params?: Record<string, string> }; hrefLabel?: string;
}

/**
 * Indicateur : l'icône, le libellé, la valeur et sa variation. États : « — » + « Période sans données » (aucune donnée sur la période), « 0 » + texte (zéro réel),
 * « Indisponible » + cause + « Réessayer » (jamais un zéro), droit absent. Cliquable quand il ouvre une vue filtrée.
 */
export function KpiTile(k: KpiProps) {
  const body = (
    <View style={{ flexDirection: 'row', gap: spacing.md, alignItems: 'flex-start' }}>
      <View style={{ width: 46, height: 46, borderRadius: radii.md, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' }}><Ionicons name={k.icon} size={24} color={colors.accentStrong} /></View>
      <View style={{ flex: 1, gap: 2 }}>
        <Text variant="small" style={{ fontWeight: typography.weight.medium }}>{k.label}</Text>
        {k.state === 'loading' ? <Skeleton width="40%" height={30} /> : k.state === 'unavailable' ? (
          <View style={{ gap: spacing.xs, alignItems: 'flex-start' }}>
            <Badge testID={`kpi-${k.id}-unavailable`} label="Indisponible" tone="neutral" />
            <Text variant="caption" muted>{k.unavailableWhy ?? 'Le service ne répond pas.'}</Text>
            {k.onRetry ? <Button label="Réessayer" variant="secondary" onPress={k.onRetry} style={{ minHeight: 36 }} /> : null}
          </View>
        ) : k.state === 'denied' ? <Text variant="caption" muted testID={`kpi-${k.id}-denied`}>{k.deniedText ?? 'Réservé à certains rôles.'}</Text>
          : k.state === 'empty-period' || k.value === null ? (
            <View style={{ gap: spacing.xs, alignItems: 'flex-start' }}>
              <Text variant="title" testID={`kpi-${k.id}-value`}>—</Text>
              <Badge testID={`kpi-${k.id}-empty`} label="Période sans données" tone="neutral" />
              <Text variant="caption" muted>{k.emptyText ?? 'Aucune donnée source sur la période.'}</Text>
            </View>
          ) : (
            <View style={{ gap: 2 }}>
              <CountUp value={k.value} format={k.display} testID={`kpi-${k.id}-value`} />
              {k.change !== undefined ? <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, flexWrap: 'wrap' }}><DeltaPill value={k.change} text={k.changeText ?? '—'} inverse={k.inverse} /><Text variant="caption" muted>vs période précédente</Text></View> : null}
              {k.state === 'zero' ? <Text variant="caption" style={{ color: colors.accentStrong, fontWeight: typography.weight.medium }} testID={`kpi-${k.id}-zero`}>{k.zeroText ?? 'Aucun'}</Text> : null}
              {k.caption ? <Text variant="caption" muted>{k.caption}</Text> : null}
            </View>
          )}
        {k.href && k.state !== 'denied' && k.state !== 'unavailable' ? <Text variant="caption" style={{ color: colors.accentStrong, fontWeight: typography.weight.bold, marginTop: spacing.xs }}>{k.hrefLabel ?? 'Voir le détail'} →</Text> : null}
      </View>
    </View>
  );
  const style = { flex: 1, padding: spacing.lg } as const;   // la largeur (flexBasis) est portée par l'enveloppe `Arrive` ; ici la carte remplit simplement son enveloppe
  return k.href && k.state !== 'unavailable' && k.state !== 'denied'
    ? <Card testID={`kpi-${k.id}`} accessibilityLabel={t(`${k.label} : ouvrir la vue filtrée`)} onPress={() => go(k.href!)} style={style}>{body}</Card>
    : <Card testID={`kpi-${k.id}`} style={style}>{body}</Card>;
}

// ---- À traiter -------------------------------------------------------------------------------------------------------------------------
const toneIcon: Record<TodoItem['tone'], { icon: IconName; fg: string; bg: string }> = {
  danger: { icon: 'alert-circle-outline', fg: '#7F1D1D', bg: '#FEE2E2' },
  warning: { icon: 'warning-outline', fg: '#7C2D12', bg: '#FEF3C7' },
  info: { icon: 'construct-outline', fg: colors.accentStrong, bg: colors.accentSoft },
};

export function TodoCard({ items, unavailable, loading, onRetry }: { items: TodoItem[]; unavailable: TodoSource[]; loading: boolean; onRetry?: () => void }) {
  return (
    <Card testID="todo" style={{ flex: 1, gap: spacing.sm, padding: spacing.lg }}>
      <Text variant="heading" style={{ fontSize: typography.size.xl }}>À traiter</Text>
      {loading ? <><Skeleton height={60} /><Skeleton height={60} /></> : null}
      {items.map((item) => {
        const c = toneIcon[item.tone];
        return (
          <Pressable key={item.id} testID={`todo-item-${item.id}`} accessibilityRole="link" accessibilityLabel={t(`${item.title}. ${item.detail}. Ouvrir la vue filtrée.`)} onPress={() => go(item.href)}
            style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: spacing.md, padding: spacing.md, borderRadius: radii.md, borderWidth: 1, borderColor: colors.border, backgroundColor: pressed ? colors.accentSoft : colors.surface })}>
            <View style={{ width: 42, height: 42, borderRadius: radii.md, backgroundColor: c.bg, alignItems: 'center', justifyContent: 'center' }}><Ionicons name={c.icon} size={22} color={c.fg} /></View>
            <View style={{ flex: 1, gap: 1 }}>
              <Text style={{ fontWeight: typography.weight.bold }}>{item.title}</Text>
              <Text variant="caption" muted>{item.detail}</Text>
            </View>
            <View style={{ backgroundColor: c.bg, borderRadius: radii.pill, paddingHorizontal: spacing.sm + 2, paddingVertical: 3 }}><Text variant="caption" style={{ color: c.fg, fontWeight: typography.weight.bold }}>{item.tag}</Text></View>
            <Ionicons name="chevron-forward" size={18} color={colors.inkMuted} />
          </Pressable>
        );
      })}
      {unavailable.map((u) => (
        <View key={u.id} testID={`todo-unavailable-${u.id}`} style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, flexWrap: 'wrap', padding: spacing.md, borderRadius: radii.md, backgroundColor: colors.surfaceAlt }}>
          <Badge label="Indisponible" tone="neutral" /><Text variant="small" style={{ flex: 1 }}>{u.label} : {u.why}. Ce bloc ne dit PAS que tout va bien.</Text>
          {onRetry ? <Button label="Réessayer" variant="secondary" onPress={onRetry} style={{ minHeight: 36 }} /> : null}
        </View>
      ))}
      {!loading && items.length === 0 && unavailable.length === 0 ? <Text muted testID="todo-empty">Rien à traiter : aucune alerte de stock, de paiement, d’entrepôt ni de dossier en attente.</Text> : null}
    </Card>
  );
}

// ---- dossiers récents -----------------------------------------------------------------------------------------------------------------
export function RecentRepairsCard({ state, items, totalAll, periodLong, widenable, onWiden, unavailableWhy, onRetry, deniedText }: {
  state: BlockState; items: RepairLite[]; totalAll: number; periodLong: string; widenable: boolean; onWiden: () => void; unavailableWhy?: string; onRetry?: () => void; deniedText?: string;
}) {
  const { width } = useWindowDimensions();
  const wide = width >= 900;
  const cols = [['Dossier', 1.1], ['Machine', 1.6], ['Pièces', 1.6], ['Statut', 1.6], ['Mis à jour', 1.6]] as const;
  return (
    <Card testID="recent-repairs" style={{ gap: spacing.sm, padding: spacing.lg }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: spacing.sm }}>
        <Text variant="heading" style={{ fontSize: typography.size.xl }}>Derniers dossiers</Text>
        <Text variant="caption" muted>Mis à jour sur {periodLong}</Text>
      </View>
      {state === 'denied' ? <Text muted testID="recent-denied">{deniedText}</Text>
        : state === 'loading' ? <Skeleton height={120} />
        : state === 'unavailable' ? (
          <View testID="recent-unavailable" style={{ gap: spacing.sm, alignItems: 'flex-start' }}>
            <Badge label="Indisponible" tone="neutral" /><Text muted>{unavailableWhy ?? 'Les dossiers ne sont pas lisibles pour le moment.'}</Text>
            {onRetry ? <Button label="Réessayer" variant="secondary" onPress={onRetry} /> : null}
          </View>
        ) : totalAll === 0 ? <Text muted testID="recent-none">Aucun dossier de réparation n’est encore enregistré.</Text>
        : items.length === 0 ? (
          <View testID="recent-empty-period" style={{ gap: spacing.sm, alignItems: 'flex-start' }}>
            <Badge label="Période sans données" tone="neutral" />
            <Text muted>Aucun dossier mis à jour sur {periodLong}. Les {totalAll} dossiers existent, ils sont plus anciens.</Text>
            {widenable ? <Button testID="recent-widen" label="Élargir à 30 jours" variant="secondary" onPress={onWiden} /> : null}
          </View>
        ) : (
          <View accessibilityRole="list">
            {wide ? (
              <View style={{ flexDirection: 'row', paddingVertical: spacing.sm, borderBottomWidth: 1, borderColor: colors.border }} accessibilityElementsHidden>
                {cols.map(([c, f]) => <Text key={c} variant="small" style={{ flex: f, fontWeight: typography.weight.bold }}>{c}</Text>)}<View style={{ width: 24 }} />
              </View>
            ) : null}
            {items.map((r) => {
              const parts = [r.category, ...(r.additional_categories ?? [])].filter(Boolean) as string[];
              const piecesText = parts.length ? `${categoryLabel[parts[0]] ?? parts[0]}${parts.length > 1 ? ` +${parts.length - 1}` : ''}` : 'Toutes catégories';
              const when = formatDateTime(r.updated_at ?? r.created_at);
              return (
                <Pressable key={r.id} testID={`recent-row-${r.id}`} accessibilityRole="link" accessibilityLabel={t(`Dossier ${shortId(r.id)}, ${r.equipment_model}, ${piecesText}. Ouvrir.`)} onPress={() => go({ pathname: '/repairs', params: { open: r.id } })}
                  style={({ pressed }) => ({ flexDirection: wide ? 'row' : 'column', alignItems: wide ? 'center' : 'flex-start', gap: wide ? 0 : 2, paddingVertical: spacing.md, borderBottomWidth: 1, borderColor: colors.border, backgroundColor: pressed ? colors.accentSoft : 'transparent' })}>
                  <Text style={{ flex: wide ? 1.1 : undefined, color: colors.accentStrong, fontWeight: typography.weight.bold }}>{shortId(r.id)}</Text>
                  <Text style={{ flex: wide ? 1.6 : undefined }}>{r.equipment_model}</Text>
                  <Text style={{ flex: wide ? 1.6 : undefined }} muted={!wide}>{piecesText}</Text>
                  <View style={{ flex: wide ? 1.6 : undefined, alignItems: 'flex-start' }}><RepairStatusBadge status={r.status} /></View>
                  <Text style={{ flex: wide ? 1.6 : undefined }} variant={wide ? 'body' : 'caption'} muted={!wide}>{when}</Text>
                  {wide ? <Ionicons name="chevron-forward" size={18} color={colors.inkMuted} style={{ width: 24 }} /> : null}
                </Pressable>
              );
            })}
          </View>
        )}
    </Card>
  );
}
