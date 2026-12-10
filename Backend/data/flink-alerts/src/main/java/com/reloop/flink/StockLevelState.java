package com.reloop.flink;

/**
 * État conservé par Flink pour UNE clé (référence, entrepôt) : niveau recalculé par somme des écarts et mémoire de ce qui a déjà été annoncé,
 * pour n'émettre qu'à chaque changement (ouverture, évolution du disponible ou de la sévérité, résolution) et non à chaque mouvement.
 */
public class StockLevelState {
    public long onHand;
    public long reserved;
    public long lastEventAtMillis;
    public boolean announcedLow;
    public long announcedAvailable;
    public String announcedSeverity;

    public StockLevelState() {
    }
}
