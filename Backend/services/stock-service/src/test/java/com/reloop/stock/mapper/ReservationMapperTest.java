package com.reloop.stock.mapper;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

import com.reloop.stock.dto.ReservationItemResponse;
import com.reloop.stock.dto.ReservationResponse;
import com.reloop.stock.repository.ReservationHead;
import org.junit.jupiter.api.Test;

/** Une réservation appartient soit à une commande, soit à une réparation (jamais aux deux) : le mapper recopie fidèlement l'en-tête et ses lignes. */
class ReservationMapperTest {

    @Test
    void orderReservationKeepsItsOrderAndItems() {
        UUID id = UUID.randomUUID();
        OffsetDateTime expires = OffsetDateTime.parse("2026-11-20T10:00:00Z");
        ReservationResponse r = ReservationMapper.toResponse(id, head(77L, null, "ACTIVE", expires),
                List.of(new ReservationItemResponse(1001, 1, 2)));
        assertEquals(id, r.id());
        assertEquals(77L, r.orderId());
        assertNull(r.repairId());
        assertEquals("ACTIVE", r.status());
        assertEquals(expires, r.expiresAt());
        assertEquals(1, r.items().size());
    }

    @Test
    void repairReservationHasNoOrder() {
        UUID repair = UUID.randomUUID();
        ReservationResponse r = ReservationMapper.toResponse(UUID.randomUUID(), head(null, repair, "CONFIRMED", null), List.of());
        assertNull(r.orderId());
        assertEquals(repair, r.repairId());
    }

    private static ReservationHead head(Long orderId, UUID repairId, String status, OffsetDateTime expiresAt) {
        return new ReservationHead() {
            public Long getOrderId() { return orderId; }
            public UUID getRepairId() { return repairId; }
            public String getStatus() { return status; }
            public OffsetDateTime getExpiresAt() { return expiresAt; }
        };
    }
}
