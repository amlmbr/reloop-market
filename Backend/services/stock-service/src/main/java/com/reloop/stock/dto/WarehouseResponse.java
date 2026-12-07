package com.reloop.stock.dto;

/** Entrepôt avec son taux de remplissage. */
public record WarehouseResponse(long id, String code, String name, int capacityUnits, long usedUnits, long reservedUnits,
                            double fillRatePct, String status) {}
