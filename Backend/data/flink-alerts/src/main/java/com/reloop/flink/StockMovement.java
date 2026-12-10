package com.reloop.flink;

/**
 * Mouvement de stock extrait d'un événement {@code stock.movement} (topic reloop.inventory.events) : les seuls champs dont la règle a besoin.
 * Classe « POJO Flink » (champs publics, constructeur vide) pour que Flink la sérialise sans repli sur Kryo.
 */
public class StockMovement {
    public String eventId;
    public long occurredAtMillis;
    public long productId;
    public long warehouseId;
    public long quantityDelta;
    public long reservedDelta;

    public StockMovement() {
    }

    public StockMovement(String eventId, long occurredAtMillis, long productId, long warehouseId, long quantityDelta, long reservedDelta) {
        this.eventId = eventId;
        this.occurredAtMillis = occurredAtMillis;
        this.productId = productId;
        this.warehouseId = warehouseId;
        this.quantityDelta = quantityDelta;
        this.reservedDelta = reservedDelta;
    }

    /** Clé de partitionnement et d'état : un niveau de stock par référence et par entrepôt (la même clé que la clé d'alerte de Spark). */
    public String key() {
        return productId + ":" + warehouseId;
    }
}
