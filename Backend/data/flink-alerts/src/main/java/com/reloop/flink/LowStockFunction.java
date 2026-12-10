package com.reloop.flink;

import org.apache.flink.api.common.state.MapState;
import org.apache.flink.api.common.state.MapStateDescriptor;
import org.apache.flink.api.common.state.StateTtlConfig;
import org.apache.flink.api.common.state.ValueState;
import org.apache.flink.api.common.state.ValueStateDescriptor;
import org.apache.flink.api.common.time.Time;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.configuration.Configuration;
import org.apache.flink.metrics.Counter;
import org.apache.flink.streaming.api.functions.KeyedProcessFunction;
import org.apache.flink.util.Collector;

/**
 * Cœur du job : pour chaque (référence, entrepôt), part du niveau de l'INSTANTANÉ batch (contrat de consolidation, ADR-034), puis ajoute chaque mouvement reçu (état géré par Flink,
 * sauvegardé par les points de contrôle) et émet l'alerte de stock bas à chaque CHANGEMENT d'état.
 *
 * <ul>
 *   <li>Idempotence : un événement déjà vu (même {@code event_id}) est ignoré. La mémoire des identifiants est bornée par une durée de vie (24 h) :
 *       un doublon plus tardif que cela ne serait pas reconnu ; c'est une limite assumée, détectée par la réconciliation batch (ADR-034).</li>
 *   <li>Émission : alerte active si disponible ≤ seuil (critique à ≤ 0) ; résolue une seule fois au retour au-dessus du seuil.
 *       Rien n'est émis pour une référence qui n'a jamais été en alerte.</li>
 *   <li>Aucune écriture ici : l'enregistrement part vers le puits JDBC, dont la procédure côté base route vers {@code alerts} ou {@code alerts_shadow}.</li>
 * </ul>
 */
public class LowStockFunction extends KeyedProcessFunction<String, StockMovement, AlertRecord> {

    private static final long DEDUP_TTL_HOURS = 24;

    private final int threshold;
    private final BaselineProvider baselines;
    private transient ValueState<StockLevelState> level;
    private transient MapState<String, Boolean> seen;
    private transient Counter duplicates;
    private transient Counter emittedActive;
    private transient Counter emittedResolved;
    private transient Counter baselineLoads;

    public LowStockFunction(int threshold, BaselineProvider baselines) {
        this.threshold = threshold;
        this.baselines = baselines;
    }

    @Override
    public void open(Configuration parameters) throws Exception {
        baselines.open();
        level = getRuntimeContext().getState(new ValueStateDescriptor<>("stock-level", StockLevelState.class));
        MapStateDescriptor<String, Boolean> seenDescriptor = new MapStateDescriptor<>("seen-event-ids", Types.STRING, Types.BOOLEAN);
        seenDescriptor.enableTimeToLive(StateTtlConfig.newBuilder(Time.hours(DEDUP_TTL_HOURS)).build());
        seen = getRuntimeContext().getMapState(seenDescriptor);
        duplicates = getRuntimeContext().getMetricGroup().counter("duplicate_events");
        emittedActive = getRuntimeContext().getMetricGroup().counter("alerts_active_emitted");
        emittedResolved = getRuntimeContext().getMetricGroup().counter("alerts_resolved_emitted");
        baselineLoads = getRuntimeContext().getMetricGroup().counter("baseline_loads");
    }

    @Override
    public void close() throws Exception {
        baselines.close();
    }

    @Override
    public void processElement(StockMovement m, Context ctx, Collector<AlertRecord> out) throws Exception {
        if (seen.contains(m.eventId)) {
            duplicates.inc();
            return;
        }
        seen.put(m.eventId, Boolean.TRUE);

        StockLevelState s = level.value();
        if (s == null) {                                   // première apparition de la clé : le niveau de départ vient de la couche batch (instantané), pas de zéro
            Baseline b = baselines.load(m.productId, m.warehouseId);
            baselineLoads.inc();
            s = new StockLevelState();
            s.onHand = b.onHand();
            s.reserved = b.reserved();
            s.lastEventAtMillis = b.lastEventAtMillis();
        }
        s.onHand += m.quantityDelta;
        s.reserved += m.reservedDelta;
        s.lastEventAtMillis = Math.max(s.lastEventAtMillis, m.occurredAtMillis);

        LowStockRule.Verdict v = LowStockRule.evaluate(s.onHand, s.reserved, threshold);
        String key = LowStockRule.key(m.productId, m.warehouseId);
        String subject = LowStockRule.subject(m.productId, m.warehouseId);
        if (v.low()) {
            boolean changed = !s.announcedLow || s.announcedAvailable != v.available() || !v.severity().equals(s.announcedSeverity);
            if (changed) {
                out.collect(new AlertRecord(key, LowStockRule.TYPE, v.severity(), subject,
                        LowStockRule.message(m.productId, m.warehouseId, v.available(), threshold), s.lastEventAtMillis, true));
                emittedActive.inc();
            }
            s.announcedLow = true;
            s.announcedAvailable = v.available();
            s.announcedSeverity = v.severity();
        } else if (s.announcedLow) {
            out.collect(new AlertRecord(key, LowStockRule.TYPE, "INFO", subject, "Stock rétabli", s.lastEventAtMillis, false));
            emittedResolved.inc();
            s.announcedLow = false;
            s.announcedSeverity = null;
        }
        level.update(s);
    }
}
