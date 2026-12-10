package com.reloop.flink;

/**
 * Règle « stock bas », identique à celle du pipeline Spark (pipeline.py, stock_batch) : une référence est en alerte quand son stock DISPONIBLE
 * (en stock moins réservé) est inférieur ou égal au seuil ; critique à zéro ou moins. Fonction pure : aucune dépendance à Flink ni à la base,
 * donc testable seule et comparable ligne à ligne à l'autre moteur.
 */
public final class LowStockRule {

    public static final String TYPE = "LOW_STOCK";

    private LowStockRule() {
    }

    /** Verdict de la règle pour un niveau donné. */
    public record Verdict(boolean low, long available, String severity) {
    }

    public static Verdict evaluate(long onHand, long reserved, int threshold) {
        long available = onHand - reserved;
        boolean low = available <= threshold;
        return new Verdict(low, available, low ? (available <= 0 ? "CRITICAL" : "WARNING") : "INFO");
    }

    public static String key(long productId, long warehouseId) {
        return TYPE + ":" + productId + ":" + warehouseId;
    }

    public static String subject(long productId, long warehouseId) {
        return productId + "/" + warehouseId;
    }

    /** Même formulation que Spark, pour que l'écran et les e-mails ne dépendent pas du moteur. */
    public static String message(long productId, long warehouseId, long available, int threshold) {
        return "Référence " + productId + ", entrepôt " + warehouseId + " : " + available + " unité(s) disponible(s) (seuil d'alerte " + threshold + ").";
    }
}
