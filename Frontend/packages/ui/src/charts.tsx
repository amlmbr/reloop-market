/**
 * Graphiques SVG sans dépendance de graphes (react-native-svg uniquement) : sparkline, aires, barres, anneau, jauge, carte de chaleur, entonnoir.
 * Principes : (1) chaque graphique porte un résumé TEXTUEL (accessibilityLabel) et sa légende en texte ; (2) la couleur ne porte jamais le sens seule
 * (valeurs et libellés affichés) ; (3) palette à contraste ≥ 3:1 sur fond blanc (éléments graphiques, WCAG 1.4.11) ; (4) animations coupées si
 * l'utilisateur demande moins de mouvement ; (5) aucune donnée inventée : les composants ne font que dessiner ce qu'on leur donne.
 */
import { t } from './i18n';
import React, { useEffect, useId, useState } from 'react';
import { AccessibilityInfo, Platform, View, type LayoutChangeEvent } from 'react-native';
import Svg, { Circle, Defs, G, Line, LinearGradient, Path, Rect, Stop, Text as SvgText } from 'react-native-svg';
import { colors, radii, spacing, status as statusColors, decimal } from '@reloop/design-tokens';
import { Card, Text } from './index';

export const chartPalette = ['#0F6B4F', '#0369A1', '#B45309', '#BE123C', '#7C3AED', '#0E7490', '#047857', '#475569'] as const;

// ---- utilitaires ----------------------------------------------------------------------------------------------------------
function useWidth(initial = 320): [number, (e: LayoutChangeEvent) => void] {
  const [w, setW] = useState(initial);
  return [w, (e) => { const next = Math.round(e.nativeEvent.layout.width); if (next > 0 && next !== w) setW(next); }];
}

/** Courbe lissée (Catmull-Rom → Bézier) : pas de dépassement visuel sur de petites séries. */
export function smoothPath(pts: [number, number][]): string {
  if (pts.length === 0) return '';
  if (pts.length === 1) return `M${pts[0][0]},${pts[0][1]}`;
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] ?? pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] ?? p2;
    const lo = Math.min(p1[1], p2[1]), hi = Math.max(p1[1], p2[1]);
    const clamp = (v: number) => Math.max(lo, Math.min(hi, v)); // la courbe ne dépasse jamais ses deux points voisins : pas de valeur négative inventée
    const c1x = p1[0] + (p2[0] - p0[0]) / 6, c1y = clamp(p1[1] + (p2[1] - p0[1]) / 6);
    const c2x = p2[0] - (p3[0] - p1[0]) / 6, c2y = clamp(p2[1] - (p3[1] - p1[1]) / 6);
    d += ` C${c1x.toFixed(1)},${c1y.toFixed(1)} ${c2x.toFixed(1)},${c2y.toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
  }
  return d;
}

export function niceMax(v: number): number {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}

const compact = (n: number) => (n >= 1_000_000 ? `${decimal((n / 1_000_000).toFixed(1))} M` : n >= 10_000 ? `${Math.round(n / 1000)} k` : n >= 1000 ? `${decimal((n / 1000).toFixed(1))} k` : String(Math.round(n)));

// ---- nombre animé ------------------------------------------------------------------------------------------------------------
export function useCountUp(target: number, durationMs = 700): number {
  const [value, setValue] = useState(target);
  const [reduce, setReduce] = useState(false);
  useEffect(() => { void AccessibilityInfo.isReduceMotionEnabled?.().then(setReduce).catch(() => undefined); }, []);
  useEffect(() => {
    if (reduce || typeof requestAnimationFrame === 'undefined') { setValue(target); return; }
    let raf = 0;
    let from = value;
    const t0 = performance.now();   // horloge MONOTONE : une horloge murale figée ou corrigée (tests, changement d'heure) ne doit pas bloquer l'animation
    const tick = () => {
      const k = Math.min(1, (performance.now() - t0) / durationMs);
      const eased = 1 - (1 - k) ** 3;
      setValue(from + (target - from) * eased);
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target, reduce]);
  return value;
}

export function CountUp({ value, format = (n: number) => String(Math.round(n)), style, testID }: { value: number; format?: (n: number) => string; style?: object; testID?: string }) {
  const v = useCountUp(value);
  return <Text variant="title" style={style} testID={testID}>{format(v)}</Text>;
}

// ---- cartes -----------------------------------------------------------------------------------------------------------------
export function ChartCard({ title, subtitle, right, children, testID, style }: { title: string; subtitle?: string; right?: React.ReactNode; children: React.ReactNode; testID?: string; style?: object }) {
  return (
    <Card testID={testID} style={[{ gap: spacing.md, padding: spacing.lg }, style]}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: spacing.md, flexWrap: 'wrap' }}>
        <View style={{ gap: 2, flexShrink: 1 }}>
          <Text variant="heading">{title}</Text>
          {subtitle ? <Text variant="caption" muted>{subtitle}</Text> : null}
        </View>
        {right}
      </View>
      {children}
    </Card>
  );
}

// ---- sparkline ---------------------------------------------------------------------------------------------------------------
export function Sparkline({ values, color = chartPalette[0], height = 40, testID }: { values: number[]; color?: string; height?: number; testID?: string }) {
  const [w, onLayout] = useWidth(120);
  const id = useId().replace(/:/g, '');
  const max = Math.max(1, ...values), min = Math.min(0, ...values);
  const pts: [number, number][] = values.map((v, i) => [values.length === 1 ? w / 2 : (i / (values.length - 1)) * w, height - 3 - ((v - min) / (max - min || 1)) * (height - 8)]);
  const line = smoothPath(pts);
  const label = values.length ? `Tendance sur ${values.length} points : de ${compact(values[0])} à ${compact(values[values.length - 1])}, maximum ${compact(max)}.` : 'Aucune donnée';
  return (
    <View onLayout={onLayout} style={{ width: '100%' }} testID={testID} accessible accessibilityRole="image" accessibilityLabel={t(label)}>
      <Svg width={w} height={height}>
        <Defs><LinearGradient id={`sp${id}`} x1="0" y1="0" x2="0" y2="1"><Stop offset="0" stopColor={color} stopOpacity={0.28} /><Stop offset="1" stopColor={color} stopOpacity={0} /></LinearGradient></Defs>
        {pts.length > 1 ? <Path d={`${line} L${w},${height} L0,${height} Z`} fill={`url(#sp${id})`} /> : null}
        <Path d={line} stroke={color} strokeWidth={2} fill="none" strokeLinecap="round" />
        {pts.length ? <Circle cx={pts[pts.length - 1][0]} cy={pts[pts.length - 1][1]} r={3} fill={color} /> : null}
      </Svg>
    </View>
  );
}

// ---- aires ---------------------------------------------------------------------------------------------------------------------
export interface Series { id: string; label: string; color: string; values: number[]; format?: (n: number) => string }

export function AreaChart({ series, labels, height = 240, ariaLabel, testID }: { series: Series[]; labels: string[]; height?: number; ariaLabel: string; testID?: string }) {
  const [w, onLayout] = useWidth(560);
  const id = useId().replace(/:/g, '');
  const [active, setActive] = useState<number | null>(null);
  const padL = 44, padR = 12, padT = 12, padB = 26;
  const iw = Math.max(10, w - padL - padR), ih = height - padT - padB;
  const n = labels.length;
  const max = niceMax(Math.max(1, ...series.flatMap((s) => s.values)));
  const x = (i: number) => padL + (n <= 1 ? iw / 2 : (i / (n - 1)) * iw);
  const y = (v: number) => padT + ih - (v / max) * ih;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((k) => k * max);
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 64))));
  const summary = `${ariaLabel}. ${series.map((s) => `${s.label} : total ${compact(s.values.reduce((a, b) => a + b, 0))}, maximum ${compact(Math.max(0, ...s.values))}`).join(' ; ')}.`;
  return (
    <View onLayout={onLayout} testID={testID} style={{ width: '100%' }}>
      <View accessible accessibilityRole="image" accessibilityLabel={summary}>
        <Svg width={w} height={height}>
          <Defs>{series.map((s) => <LinearGradient key={s.id} id={`ar${id}${s.id}`} x1="0" y1="0" x2="0" y2="1"><Stop offset="0" stopColor={s.color} stopOpacity={0.30} /><Stop offset="1" stopColor={s.color} stopOpacity={0.02} /></LinearGradient>)}</Defs>
          {ticks.map((t) => (
            <G key={t}>
              <Line x1={padL} x2={w - padR} y1={y(t)} y2={y(t)} stroke={colors.border} strokeWidth={1} strokeDasharray={t === 0 ? undefined : '3 4'} />
              <SvgText x={padL - 8} y={y(t) + 4} fontSize={11} fill={colors.inkMuted} textAnchor="end">{compact(t)}</SvgText>
            </G>
          ))}
          {labels.map((l, i) => (i % every === 0 ? <SvgText key={i} x={x(i)} y={height - 8} fontSize={11} fill={colors.inkMuted} textAnchor="middle">{l}</SvgText> : null))}
          {series.map((s) => {
            const pts: [number, number][] = s.values.map((v, i) => [x(i), y(v)]);
            return (
              <G key={s.id}>
                {pts.length > 1 ? <Path d={`${smoothPath(pts)} L${x(n - 1)},${y(0)} L${x(0)},${y(0)} Z`} fill={`url(#ar${id}${s.id})`} /> : null}
                <Path d={smoothPath(pts)} stroke={s.color} strokeWidth={2.5} fill="none" strokeLinecap="round" strokeLinejoin="round" />
              </G>
            );
          })}
          {active !== null ? (
            <G>
              <Line x1={x(active)} x2={x(active)} y1={padT} y2={padT + ih} stroke={colors.inkMuted} strokeWidth={1} />
              {series.map((s) => <Circle key={s.id} cx={x(active)} cy={y(s.values[active] ?? 0)} r={4.5} fill="#FFFFFF" stroke={s.color} strokeWidth={2.5} />)}
            </G>
          ) : null}
          {labels.map((_, i) => (
            <Rect key={`hit${i}`} x={x(i) - iw / Math.max(1, n - 1) / 2} y={padT} width={iw / Math.max(1, n - 1)} height={ih} fill="transparent"
              onPress={() => setActive((a) => (a === i ? null : i))} {...(Platform.OS === 'web' ? ({ onMouseEnter: () => setActive(i), onMouseLeave: () => setActive(null) } as object) : {})} />
          ))}
        </Svg>
      </View>
      {active !== null ? (
        <View testID={`${testID ?? 'area'}-tooltip`} accessibilityLiveRegion="polite" style={{ position: 'absolute', top: 4, left: Math.min(Math.max(x(active) - 70, 4), Math.max(4, w - 150)), backgroundColor: colors.ink, borderRadius: radii.md, paddingVertical: 6, paddingHorizontal: 10, gap: 2 }}>
          <Text variant="caption" style={{ color: '#FFFFFF', fontWeight: '700' }}>{labels[active]}</Text>
          {series.map((s) => <Text key={s.id} variant="caption" style={{ color: '#FFFFFF' }}>{`${s.label} : ${(s.format ?? compact)(s.values[active] ?? 0)}`}</Text>)}
        </View>
      ) : null}
      <View style={{ flexDirection: 'row', gap: spacing.lg, flexWrap: 'wrap', marginTop: spacing.sm }}>
        {series.map((s) => <View key={s.id} style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.xs }}><View style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: s.color }} /><Text variant="small">{s.label}</Text></View>)}
      </View>
    </View>
  );
}

// ---- barres --------------------------------------------------------------------------------------------------------------------
export function BarChart({ data, height = 200, color = chartPalette[0], ariaLabel, format = compact, testID }: { data: { label: string; value: number; color?: string }[]; height?: number; color?: string; ariaLabel: string; format?: (n: number) => string; testID?: string }) {
  const [w, onLayout] = useWidth(420);
  const padB = 40, padT = 18;
  const max = niceMax(Math.max(1, ...data.map((d) => d.value)));
  const bw = Math.max(8, Math.min(48, (w / Math.max(1, data.length)) * 0.6));
  const ih = height - padB - padT;
  return (
    <View onLayout={onLayout} testID={testID} accessible accessibilityRole="image" accessibilityLabel={`${ariaLabel}. ${data.map((d) => `${d.label} : ${format(d.value)}`).join(' ; ')}.`}>
      <Svg width={w} height={height}>
        <Line x1={0} x2={w} y1={padT + ih} y2={padT + ih} stroke={colors.border} />
        {data.map((d, i) => {
          const cx = ((i + 0.5) / data.length) * w;
          const h = (d.value / max) * ih;
          return (
            <G key={d.label}>
              <Rect x={cx - bw / 2} y={padT + ih - h} width={bw} height={Math.max(h, d.value > 0 ? 2 : 0)} rx={6} fill={d.color ?? color} />
              <SvgText x={cx} y={padT + ih - h - 6} fontSize={11} fill={colors.ink} textAnchor="middle" fontWeight="700">{format(d.value)}</SvgText>
              <SvgText x={cx} y={height - 16} fontSize={11} fill={colors.inkMuted} textAnchor="middle">{d.label.length > 12 ? `${d.label.slice(0, 11)}…` : d.label}</SvgText>
            </G>
          );
        })}
      </Svg>
    </View>
  );
}

// ---- anneau -----------------------------------------------------------------------------------------------------------------------
export function Donut({ slices, size = 176, centerValue, centerLabel, testID }: { slices: { label: string; value: number; color: string }[]; size?: number; centerValue?: string; centerLabel?: string; testID?: string }) {
  const total = slices.reduce((n, s) => n + s.value, 0);
  const r = size / 2 - 14, c = 2 * Math.PI * r;
  let offset = 0;
  const summary = total ? `Répartition de ${total} éléments : ${slices.map((s) => `${s.label} ${s.value} (${Math.round((s.value / total) * 100)} %)`).join(', ')}.` : 'Aucune donnée';
  return (
    <View testID={testID} style={{ flexDirection: 'row', gap: spacing.lg, alignItems: 'center', flexWrap: 'wrap' }}>
      <View accessible accessibilityRole="image" accessibilityLabel={summary} style={{ width: size, height: size }}>
        <Svg width={size} height={size}>
          <Circle cx={size / 2} cy={size / 2} r={r} stroke={colors.surfaceAlt} strokeWidth={22} fill="none" />
          {total ? slices.map((s) => {
            const len = (s.value / total) * c;
            const el = <Circle key={s.label} cx={size / 2} cy={size / 2} r={r} stroke={s.color} strokeWidth={22} fill="none" strokeDasharray={`${Math.max(len - 2, 0)} ${c}`} strokeDashoffset={-offset} rotation={-90} origin={`${size / 2}, ${size / 2}`} />;
            offset += len;
            return el;
          }) : null}
        </Svg>
        <View style={{ position: 'absolute', inset: 0, alignItems: 'center', justifyContent: 'center' }} pointerEvents="none">
          <Text variant="title">{centerValue ?? String(total)}</Text>
          {centerLabel ? <Text variant="caption" muted>{centerLabel}</Text> : null}
        </View>
      </View>
      <View style={{ gap: spacing.xs, flexShrink: 1 }}>
        {slices.map((s) => (
          <View key={s.label} style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm }}>
            <View style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: s.color }} />
            <Text variant="small">{`${s.label} · ${s.value}${total ? ` (${Math.round((s.value / total) * 100)} %)` : ''}`}</Text>
          </View>
        ))}
      </View>
    </View>
  );
}

// ---- jauge ----------------------------------------------------------------------------------------------------------------------
export function RingGauge({ value, label, sublabel, size = 112, warnAt = 80, dangerAt = 90, testID }: { value: number; label: string; sublabel?: string; size?: number; warnAt?: number; dangerAt?: number; testID?: string }) {
  const v = Math.max(0, Math.min(100, value));
  const color = v > dangerAt ? statusColors.danger.fg : v > warnAt ? '#B45309' : chartPalette[0];
  const r = size / 2 - 10, c = 2 * Math.PI * r;
  const shown = useCountUp(v);
  return (
    <View testID={testID} style={{ alignItems: 'center', gap: spacing.xs }} accessible accessibilityRole="image" accessibilityLabel={t(`${label} : ${decimal(v.toString())} % rempli${v > dangerAt ? ', saturation proche' : ''}.`)}>
      <View style={{ width: size, height: size }}>
        <Svg width={size} height={size}>
          <Circle cx={size / 2} cy={size / 2} r={r} stroke={colors.surfaceAlt} strokeWidth={10} fill="none" />
          <Circle cx={size / 2} cy={size / 2} r={r} stroke={color} strokeWidth={10} fill="none" strokeLinecap="round" strokeDasharray={`${(shown / 100) * c} ${c}`} rotation={-90} origin={`${size / 2}, ${size / 2}`} />
        </Svg>
        <View style={{ position: 'absolute', inset: 0, alignItems: 'center', justifyContent: 'center' }} pointerEvents="none">
          <Text variant="heading">{`${Math.round(shown)} %`}</Text>
        </View>
      </View>
      <Text variant="small" style={{ fontWeight: '700' }}>{label}</Text>
      {sublabel ? <Text variant="caption" muted>{sublabel}</Text> : null}
    </View>
  );
}

// ---- carte de chaleur --------------------------------------------------------------------------------------------------------------
export function Heatmap({ rows, cols, cells, max, color = chartPalette[0], ariaLabel, testID }: { rows: string[]; cols: string[]; cells: number[][]; max: number; color?: string; ariaLabel: string; testID?: string }) {
  const [w, onLayout] = useWidth(560);
  const padL = 36, padT = 18;
  const cw = Math.max(8, (w - padL) / cols.length), ch = 20;
  const busiest = (() => { let b = { r: 0, c: 0, v: 0 }; cells.forEach((row, r) => row.forEach((v, c) => { if (v > b.v) b = { r, c, v }; })); return b; })();
  const summary = `${t(ariaLabel)}. ${t(max > 0 ? `Créneau le plus chargé : ${rows[busiest.r]} à ${cols[busiest.c]}, ${busiest.v} commande${busiest.v > 1 ? 's' : ''}.` : 'Aucune commande.')}`;
  return (
    <View onLayout={onLayout} testID={testID} accessible accessibilityRole="image" accessibilityLabel={summary}>
      <Svg width={w} height={padT + rows.length * ch + 4}>
        {cols.map((c, i) => (i % 3 === 0 ? <SvgText key={c} x={padL + i * cw + cw / 2} y={11} fontSize={10} fill={colors.inkMuted} textAnchor="middle">{c.replace(' h', '')}</SvgText> : null))}
        {rows.map((r, ri) => (
          <G key={r}>
            <SvgText x={padL - 6} y={padT + ri * ch + 14} fontSize={10} fill={colors.inkMuted} textAnchor="end">{r}</SvgText>
            {cells[ri].map((v, ci) => <Rect key={ci} x={padL + ci * cw + 1} y={padT + ri * ch + 1} width={cw - 2} height={ch - 2} rx={4} fill={v === 0 ? colors.surfaceAlt : color} fillOpacity={v === 0 ? 1 : 0.2 + 0.8 * (v / (max || 1))} />)}
          </G>
        ))}
      </Svg>
    </View>
  );
}

// ---- entonnoir ----------------------------------------------------------------------------------------------------------------------
export function FunnelBars({ steps, testID }: { steps: { key: string; label: string; count: number; rate: number | null }[]; testID?: string }) {
  const top = Math.max(1, steps[0]?.count ?? 1);
  return (
    <View testID={testID} style={{ gap: spacing.sm }} accessible accessibilityRole="image"
      accessibilityLabel={`${t('Entonnoir')}: ${steps.map((s) => `${t(s.label)} ${s.count}${s.rate !== null ? ` (${decimal(s.rate.toString())} %)` : ''}`).join(', ')}.`}>
      {steps.map((s, i) => (
        <View key={s.key} style={{ gap: 2 }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
            <Text variant="small">{s.label}</Text>
            <Text variant="small" style={{ fontWeight: '700' }}>{`${s.count}${s.rate !== null ? ` · ${decimal(s.rate.toString())} %` : ''}`}</Text>
          </View>
          <View style={{ height: 12, borderRadius: 6, backgroundColor: colors.surfaceAlt, overflow: 'hidden' }}>
            <View style={{ width: `${Math.max(2, (s.count / top) * 100)}%`, height: 12, borderRadius: 6, backgroundColor: chartPalette[0], opacity: 1 - i * 0.14 }} />
          </View>
        </View>
      ))}
    </View>
  );
}

/** Pastille de variation (▲ ▼ —) : flèche ET texte, jamais la couleur seule. */
export function DeltaPill({ value, text, inverse = false }: { value: number | null; text: string; inverse?: boolean }) {
  const good = value === null ? null : inverse ? value < 0 : value > 0;
  const tone = good === null || value === 0 ? statusColors.neutral : good ? statusColors.success : statusColors.danger;
  return (
    <View accessible accessibilityLabel={t(value === null ? 'Variation indisponible : pas de période précédente' : `Variation ${text} par rapport à la période précédente`)}
      style={{ flexDirection: 'row', alignItems: 'center', gap: 4, backgroundColor: tone.bg, borderRadius: radii.pill ?? 999, paddingHorizontal: 8, paddingVertical: 2, alignSelf: 'flex-start' }}>
      <Text variant="caption" style={{ color: tone.fg, fontWeight: '700' }}>{value === null || value === 0 ? '•' : value > 0 ? '▲' : '▼'} {text}</Text>
    </View>
  );
}

