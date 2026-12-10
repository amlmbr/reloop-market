package com.reloop.flink;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** Règle de stock bas : mêmes bornes et même texte que le pipeline Spark (pipeline.py, stock_batch). */
class LowStockRuleTest {

    @Test
    void theThresholdItselfIsLowAndOneAboveIsNot() {
        assertTrue(LowStockRule.evaluate(5, 0, 5).low(), "disponible = seuil : en alerte (≤)");
        assertFalse(LowStockRule.evaluate(6, 0, 5).low(), "disponible = seuil + 1 : rien");
    }

    @Test
    void reservedUnitsAreNotAvailable() {
        LowStockRule.Verdict v = LowStockRule.evaluate(10, 8, 5);
        assertTrue(v.low());
        assertEquals(2, v.available());
        assertEquals("WARNING", v.severity());
    }

    @Test
    void zeroOrLessIsCritical() {
        assertEquals("CRITICAL", LowStockRule.evaluate(3, 3, 5).severity());
        assertEquals("CRITICAL", LowStockRule.evaluate(0, 2, 5).severity(), "disponible négatif (sur-réservation) : critique");
        assertEquals("WARNING", LowStockRule.evaluate(1, 0, 5).severity());
    }

    @Test
    void keyAndMessageAreTheOnesSparkWrites() {
        assertEquals("LOW_STOCK:8654:3", LowStockRule.key(8654, 3));
        assertEquals("8654/3", LowStockRule.subject(8654, 3));
        assertEquals("Référence 8654, entrepôt 3 : 2 unité(s) disponible(s) (seuil d'alerte 5).", LowStockRule.message(8654, 3, 2, 5));
    }
}
