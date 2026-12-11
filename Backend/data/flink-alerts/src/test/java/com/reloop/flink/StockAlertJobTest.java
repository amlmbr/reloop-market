package com.reloop.flink;

import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** Garde du contrat de consolidation : le job ne démarre jamais sans instantané valide (jamais de calcul silencieusement faux). */
class StockAlertJobTest {

    private static final String TOPIC = "reloop.inventory.events";

    @Test
    void withoutASnapshotTheJobRefusesToStartAndSaysWhatToDo() {
        IllegalStateException e = assertThrows(IllegalStateException.class, () -> StockAlertJob.requireSnapshot(null, TOPIC));
        assertTrue(e.getMessage().contains("spark-snapshot"), e.getMessage());
    }

    @Test
    void aSnapshotOfAnotherTopicIsRefused() {
        SnapshotRepository.Snapshot other = new SnapshotRepository.Snapshot("s1", "reloop.orders.events", Map.of(0, 10L), List.of());
        assertThrows(IllegalStateException.class, () -> StockAlertJob.requireSnapshot(other, TOPIC));
    }

    @Test
    void aSnapshotWithoutCutOffsetsIsUnusable() {
        SnapshotRepository.Snapshot empty = new SnapshotRepository.Snapshot("s2", TOPIC, Map.of(), List.of());
        assertThrows(IllegalStateException.class, () -> StockAlertJob.requireSnapshot(empty, TOPIC));
    }

    @Test
    void anEmptyBaselineMeansNothingToReevaluateAndNeverBuildsAnEmptySource() {
        assertEquals(false, StockAlertJob.hasBaseline(List.of()));
        assertEquals(false, StockAlertJob.hasBaseline(null));
        assertEquals(true, StockAlertJob.hasBaseline(List.of(new StockMovement("e1", 1L, 7L, 1L, 0L, 0L))));
    }

    @Test
    void aValidSnapshotIsAccepted() {
        SnapshotRepository.Snapshot ok = new SnapshotRepository.Snapshot("s3", TOPIC, Map.of(0, 6549L, 1, 6645L), List.of());
        assertSame(ok, StockAlertJob.requireSnapshot(ok, TOPIC));
        assertEquals(2, ok.cutOffsets().size());
    }
}
