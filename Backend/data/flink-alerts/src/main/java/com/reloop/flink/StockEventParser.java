package com.reloop.flink;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.time.Instant;

/**
 * Lecture défensive d'un événement du topic reloop.inventory.events. Trois issues, jamais une exception qui arrêterait le job :
 * {@code STOCK} (mouvement exploitable), {@code IGNORED} (autre type d'événement, sans intérêt pour cette règle) et {@code MALFORMED}
 * (JSON illisible ou champ obligatoire absent ou mal typé : compté et journalisé, comme la quarantaine de Spark).
 */
public final class StockEventParser {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    public enum Kind { STOCK, IGNORED, MALFORMED }

    /** Résultat de lecture : le mouvement n'existe que pour {@code STOCK} ; {@code reason} n'existe que pour {@code MALFORMED}. */
    public record Parsed(Kind kind, StockMovement movement, String reason) {
    }

    private StockEventParser() {
    }

    public static Parsed parse(String json) {
        try {
            JsonNode root = MAPPER.readTree(json);
            if (root == null || !root.isObject()) {
                return bad("l'événement n'est pas un objet JSON");
            }
            String type = text(root, "event_type");
            if (type == null) {
                return bad("event_type absent");
            }
            if (!"stock.movement".equals(type)) {
                return new Parsed(Kind.IGNORED, null, null);
            }
            String eventId = text(root, "event_id");
            String occurredAt = text(root, "occurred_at");
            JsonNode payload = root.get("payload");
            if (eventId == null || eventId.isBlank()) {
                return bad("event_id absent");
            }
            if (occurredAt == null) {
                return bad("occurred_at absent");
            }
            if (payload == null || !payload.isObject()) {
                return bad("payload absent");
            }
            Long product = integer(payload, "product_id");
            Long warehouse = integer(payload, "warehouse_id");
            Long quantity = integer(payload, "quantity_delta");
            if (product == null || warehouse == null || quantity == null) {
                return bad("product_id, warehouse_id ou quantity_delta absent ou non entier");
            }
            Long reserved = payload.has("reserved_delta") ? integer(payload, "reserved_delta") : Long.valueOf(0);
            if (reserved == null) {
                return bad("reserved_delta non entier");
            }
            long at = Instant.parse(occurredAt).toEpochMilli();
            return new Parsed(Kind.STOCK, new StockMovement(eventId, at, product, warehouse, quantity, reserved), null);
        } catch (Exception e) {      // JSON illisible, date invalide : l'événement est écarté, jamais le job
            return bad(e.getClass().getSimpleName());
        }
    }

    private static Parsed bad(String reason) {
        return new Parsed(Kind.MALFORMED, null, reason);
    }

    private static String text(JsonNode node, String field) {
        JsonNode v = node.get(field);
        return v != null && v.isTextual() ? v.asText() : null;
    }

    /** Entier strict : un nombre décimal ou un texte n'est pas accepté (« 3.5 » unités n'existe pas). */
    private static Long integer(JsonNode node, String field) {
        JsonNode v = node.get(field);
        return v != null && v.isIntegralNumber() ? v.asLong() : null;
    }
}
