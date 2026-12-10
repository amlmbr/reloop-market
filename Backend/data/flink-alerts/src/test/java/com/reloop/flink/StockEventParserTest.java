package com.reloop.flink;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;

/** Lecture des événements : un événement valide est exploité, un autre type est ignoré, tout le reste est compté comme illisible sans jamais lever d'exception. */
class StockEventParserTest {

    private static final String VALID = """
            {"event_id":"3c7a50a5-5f23-4b2b-af10-9b0a880d549c","event_type":"stock.movement","schema_version":1,"occurred_at":"2026-12-07T14:22:33.156Z",
             "aggregate_id":"8654:3","correlation_id":"c","payload":{"product_id":8654,"warehouse_id":3,"movement_type":"RECEIPT","quantity_delta":30,"reserved_delta":0}}""";

    @Test
    void aValidMovementIsRead() {
        StockEventParser.Parsed p = StockEventParser.parse(VALID);
        assertEquals(StockEventParser.Kind.STOCK, p.kind());
        StockMovement m = p.movement();
        assertEquals("3c7a50a5-5f23-4b2b-af10-9b0a880d549c", m.eventId);
        assertEquals(8654, m.productId);
        assertEquals(3, m.warehouseId);
        assertEquals(30, m.quantityDelta);
        assertEquals(0, m.reservedDelta);
        assertEquals(java.time.Instant.parse("2026-12-07T14:22:33.156Z").toEpochMilli(), m.occurredAtMillis);
        assertEquals("8654:3", m.key());
    }

    @Test
    void aMissingReservedDeltaCountsAsZero() {
        String json = VALID.replace(",\"reserved_delta\":0", "");
        assertEquals(0, StockEventParser.parse(json).movement().reservedDelta);
    }

    @Test
    void anotherEventTypeIsIgnoredNotMalformed() {
        String json = VALID.replace("stock.movement", "stock.adjusted");
        StockEventParser.Parsed p = StockEventParser.parse(json);
        assertEquals(StockEventParser.Kind.IGNORED, p.kind());
        assertNull(p.movement());
    }

    @Test
    void everyBrokenInputIsMalformedAndNeverThrows() {
        String[] broken = {
                "", "pas du json", "[]", "null", "{}",
                VALID.replace("\"event_id\":\"3c7a50a5-5f23-4b2b-af10-9b0a880d549c\",", ""),
                VALID.replace("2026-12-07T14:22:33.156Z", "hier soir"),
                VALID.replace("\"product_id\":8654", "\"product_id\":\"8654\""),
                VALID.replace("\"quantity_delta\":30", "\"quantity_delta\":3.5"),
                VALID.replace("\"payload\":{", "\"payload\":[{").replace("}}", "}]}"),
        };
        for (String json : broken) {
            StockEventParser.Parsed p = StockEventParser.parse(json);
            assertEquals(StockEventParser.Kind.MALFORMED, p.kind(), "devrait être illisible : " + json);
            assertNotNull(p.reason());
            assertNull(p.movement());
        }
    }
}
