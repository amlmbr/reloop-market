package com.reloop.flink;

import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.util.CloseableIterator;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * La fonction à état s'exécute ici dans un VRAI mini-cluster Flink (état par clé, partitionnement, plusieurs sous-tâches) : ce n'est pas une simulation du calcul.
 * Seuil de 5 unités, comme en production.
 */
class LowStockFunctionTest {

    private static final int THRESHOLD = 5;
    private long clock = 1_000;

    /** Instantané batch simulé : niveau de départ par clé ; une clé absente part de zéro, comme avec l'instantané réel. */
    static class FixedBaselines implements BaselineProvider {
        private final HashMap<String, Baseline> byKey = new HashMap<>();

        FixedBaselines with(long product, long warehouse, long onHand, long reserved) {
            byKey.put(product + ":" + warehouse, new Baseline(onHand, reserved, 500));
            return this;
        }

        @Override
        public Baseline load(long productId, long warehouseId) {
            return byKey.getOrDefault(productId + ":" + warehouseId, Baseline.ZERO);
        }
    }

    private StockMovement move(String id, long product, long warehouse, long qty, long reserved) {
        return new StockMovement(id, clock += 1_000, product, warehouse, qty, reserved);
    }

    private List<AlertRecord> run(List<StockMovement> events) throws Exception {
        return run(events, new FixedBaselines());
    }

    private List<AlertRecord> run(List<StockMovement> events, BaselineProvider baselines) throws Exception {
        StreamExecutionEnvironment env = StreamExecutionEnvironment.createLocalEnvironment(2);
        DataStream<AlertRecord> alerts = env.fromData(events)
                .keyBy(StockMovement::key)
                .process(new LowStockFunction(THRESHOLD, baselines));
        List<AlertRecord> out = new ArrayList<>();
        try (CloseableIterator<AlertRecord> it = alerts.executeAndCollect()) {
            it.forEachRemaining(out::add);
        }
        return out;
    }

    private static List<AlertRecord> forKey(List<AlertRecord> all, String key) {
        return all.stream().filter(a -> a.alertKey.equals(key)).toList();
    }

    @Test
    void anAlertOpensWhenAvailableFallsToTheThresholdAndIsResolvedOnceWhenItRecovers() throws Exception {
        List<AlertRecord> out = run(List.of(
                move("e1", 1, 1, 10, 0),      // 10 disponibles : rien
                move("e2", 1, 1, 0, 8),       // 2 disponibles : ouverture (WARNING)
                move("e3", 1, 1, 20, 0)));    // 22 disponibles : résolution
        List<AlertRecord> a = forKey(out, "LOW_STOCK:1:1");
        assertEquals(2, a.size(), out.toString());
        assertTrue(a.get(0).active);
        assertEquals("WARNING", a.get(0).severity);
        assertEquals("Référence 1, entrepôt 1 : 2 unité(s) disponible(s) (seuil d'alerte 5).", a.get(0).message);
        assertEquals("1/1", a.get(0).subject);
        assertEquals(false, a.get(1).active);
        assertEquals("Stock rétabli", a.get(1).message);
    }

    @Test
    void aReferenceThatNeverWasLowProducesNothing() throws Exception {
        assertTrue(run(List.of(move("a", 2, 1, 50, 0), move("b", 2, 1, -10, 5))).isEmpty());
    }

    @Test
    void theSeverityBecomesCriticalAtZeroAndTheMessageFollowsTheLevel() throws Exception {
        List<AlertRecord> a = forKey(run(List.of(
                move("e1", 3, 1, 4, 0),       // 4 : ouverture WARNING
                move("e2", 3, 1, 0, 2),       // 2 : même sévérité, nouveau message
                move("e3", 3, 1, 0, 2))),     // 0 : CRITICAL
                "LOW_STOCK:3:1");
        assertEquals(3, a.size());
        assertEquals(List.of("WARNING", "WARNING", "CRITICAL"), a.stream().map(x -> x.severity).toList());
    }

    @Test
    void aReplayedEventIsCountedOnce() throws Exception {
        List<AlertRecord> a = forKey(run(List.of(
                move("dup", 4, 1, 3, 0),      // 3 : ouverture
                new StockMovement("dup", clock += 1_000, 4, 1, 3, 0),       // même event_id : ignoré (sinon 6, donc plus d'alerte)
                new StockMovement("dup", clock += 1_000, 4, 1, 3, 0))),
                "LOW_STOCK:4:1");
        assertEquals(1, a.size(), "un doublon ne change ni le niveau ni les alertes");
        assertTrue(a.get(0).active);
    }

    @Test
    void identicalStateIsNotAnnouncedTwice() throws Exception {
        List<AlertRecord> a = forKey(run(List.of(
                move("e1", 5, 1, 4, 0),       // 4 : ouverture
                move("e2", 5, 1, 0, 0),       // mouvement neutre : même disponible, même sévérité
                move("e3", 5, 1, 0, 0))),
                "LOW_STOCK:5:1");
        assertEquals(1, a.size());
    }

    @Test
    void referencesAndWarehousesAreIndependent() throws Exception {
        List<AlertRecord> out = run(List.of(
                move("a1", 6, 1, 2, 0),       // (6,1) bas
                move("a2", 6, 2, 100, 0),     // (6,2) sain : même référence, autre entrepôt
                move("a3", 7, 1, 1, 0)));     // (7,1) bas
        assertEquals(1, forKey(out, "LOW_STOCK:6:1").size());
        assertEquals(0, forKey(out, "LOW_STOCK:6:2").size());
        assertEquals(1, forKey(out, "LOW_STOCK:7:1").size());
    }

    @Test
    void theAlertCarriesTheEventTimeOfTheLatestMovementNotTheClockOfTheJob() throws Exception {
        List<StockMovement> events = List.of(move("e1", 8, 1, 10, 0), move("e2", 8, 1, -8, 0));
        AlertRecord a = forKey(run(events), "LOW_STOCK:8:1").get(0);
        assertEquals(events.get(1).occurredAtMillis, a.raisedAtMillis);
    }

    // ---- contrat de consolidation : le niveau de départ vient de la couche batch -----------------------------------------------------------------------------------------

    @Test
    void theLevelStartsFromTheBatchSnapshotNotFromZero() throws Exception {
        // Départ : 10 en stock, 4 réservés (6 disponibles). Un seul mouvement récent (−1) : 5 disponibles = seuil, donc alerte.
        // Calculée depuis zéro, la même clé afficherait −1 disponible (CRITICAL) : c'est précisément l'erreur que l'instantané évite.
        List<AlertRecord> out = run(List.of(move("n1", 20, 1, -1, 0)), new FixedBaselines().with(20, 1, 10, 4));
        List<AlertRecord> a = forKey(out, "LOW_STOCK:20:1");
        assertEquals(1, a.size());
        assertEquals("WARNING", a.get(0).severity);
        assertEquals("Référence 20, entrepôt 1 : 5 unité(s) disponible(s) (seuil d'alerte 5).", a.get(0).message);
    }

    @Test
    void withoutTheSnapshotTheSameEventWouldGiveAWrongCriticalAlert() throws Exception {
        List<AlertRecord> a = forKey(run(List.of(move("n1", 21, 1, -1, 0))), "LOW_STOCK:21:1");   // aucune base : niveau −1
        assertEquals("CRITICAL", a.get(0).severity, "démontre la nécessité du contrat : sans instantané, un stock de 5 serait annoncé en rupture");
    }

    @Test
    void aSnapshotKeyWithNoRecentEventIsStillEvaluatedByTheBootstrapMovement() throws Exception {
        StockMovement bootstrap = new StockMovement("snapshot:abc:22:1", 500, 22, 1, 0, 0);
        List<AlertRecord> a = forKey(run(List.of(bootstrap), new FixedBaselines().with(22, 1, 3, 0)), "LOW_STOCK:22:1");
        assertEquals(1, a.size());
        assertEquals("WARNING", a.get(0).severity);
        assertEquals(500, a.get(0).raisedAtMillis, "l'alerte porte le temps du dernier mouvement connu de l'instantané");
    }

    @Test
    void aHealthySnapshotKeyProducesNothingAndAbsentKeysStartFromZero() throws Exception {
        List<AlertRecord> out = run(List.of(new StockMovement("snapshot:abc:23:1", 500, 23, 1, 0, 0), move("n9", 24, 1, 50, 0)), new FixedBaselines().with(23, 1, 100, 0));
        assertTrue(out.isEmpty(), out.toString());
    }

    @Test
    void theBootstrapMovementIsNotCountedTwiceWhenItsIdRepeats() throws Exception {
        StockMovement b = new StockMovement("snapshot:abc:25:1", 500, 25, 1, 0, 0);
        List<AlertRecord> a = forKey(run(List.of(b, b, b), new FixedBaselines().with(25, 1, 4, 0)), "LOW_STOCK:25:1");
        assertEquals(1, a.size());
    }

    // ---- événements désordonnés et tardifs : l'état final ne dépend pas de l'ordre d'arrivée -------------------------------------------------------------------------------

    @Test
    void theFinalStateDoesNotDependOnTheOrderOfArrival() throws Exception {
        List<StockMovement> base = List.of(move("o1", 30, 1, 10, 0), move("o2", 30, 1, 0, 8), move("o3", 30, 1, 20, 0), move("o4", 30, 1, 0, 25));
        int[][] orders = {{0, 1, 2, 3}, {3, 2, 1, 0}, {1, 3, 0, 2}, {2, 0, 3, 1}, {3, 0, 2, 1}, {1, 2, 3, 0}};
        for (int[] order : orders) {
            List<StockMovement> shuffled = new ArrayList<>();
            for (int i : order) {
                shuffled.add(base.get(i));
            }
            List<AlertRecord> a = forKey(run(shuffled), "LOW_STOCK:30:1");
            AlertRecord last = a.get(a.size() - 1);
            assertTrue(last.active, java.util.Arrays.toString(order));
            assertEquals("CRITICAL", last.severity, java.util.Arrays.toString(order));
            assertEquals("Référence 30, entrepôt 1 : -3 unité(s) disponible(s) (seuil d'alerte 5).", last.message, java.util.Arrays.toString(order));
        }
    }

    @Test
    void aLateEventWithAnOlderTimestampNeverMovesTheAlertTimeBackwards() throws Exception {
        StockMovement recent = new StockMovement("late-1", 90_000, 31, 1, 2, 0);       // 2 disponibles à t = 90 s : ouverture
        StockMovement older = new StockMovement("late-2", 10_000, 31, 1, 0, 1);         // événement ANCIEN arrivé après : 1 disponible
        List<AlertRecord> a = forKey(run(List.of(recent, older)), "LOW_STOCK:31:1");
        assertEquals(2, a.size());
        assertEquals(90_000, a.get(1).raisedAtMillis, "l'heure de l'alerte reste celle du mouvement le plus récent");
        assertEquals("Référence 31, entrepôt 1 : 1 unité(s) disponible(s) (seuil d'alerte 5).", a.get(1).message, "mais le niveau tient compte de l'événement tardif");
    }

    @Test
    void aStaleDuplicateOfAnAlreadyCountedEventChangesNothing() throws Exception {
        StockMovement first = new StockMovement("v-1", 5_000, 32, 1, 3, 0);
        StockMovement staleCopy = new StockMovement("v-1", 1_000, 32, 1, 3, 0);        // même identifiant, horodatage plus ancien : version périmée
        List<AlertRecord> a = forKey(run(List.of(first, staleCopy)), "LOW_STOCK:32:1");
        assertEquals(1, a.size());
        assertEquals("Référence 32, entrepôt 1 : 3 unité(s) disponible(s) (seuil d'alerte 5).", a.get(0).message);
    }
}

