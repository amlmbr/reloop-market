package com.reloop.flink;

/**
 * Niveau de départ d'une clé, fourni par la couche BATCH : somme de tous les mouvements antérieurs aux offsets de coupure (contrat de consolidation, ADR-034).
 * Une clé inconnue de l'instantané (référence apparue depuis) part de zéro.
 */
public record Baseline(long onHand, long reserved, long lastEventAtMillis) implements java.io.Serializable {

    public static final Baseline ZERO = new Baseline(0, 0, 0);
}
