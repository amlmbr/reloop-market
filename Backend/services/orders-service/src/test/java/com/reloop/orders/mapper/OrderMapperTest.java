package com.reloop.orders.mapper;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import java.time.OffsetDateTime;
import java.util.List;

import com.reloop.orders.dto.OrderLineResponse;
import com.reloop.orders.dto.OrderResponse;
import org.junit.jupiter.api.Test;

/** La fiche détaillée recopie fidèlement l'en-tête ; une commande sans saga reste lisible. */
class OrderMapperTest {

    @Test
    void detailKeepsTheHeaderAndAllowsAMissingSaga() {
        OffsetDateTime at = OffsetDateTime.parse("2026-12-07T10:00:00Z");
        var line = new OrderLineResponse(5, "SKU-5", "Pompe", 2, 100, 200, 100, 0);
        var detail = OrderMapper.toDetail(new OrderResponse(42, 7, "CREATED", 200, "EUR", at, at, null), List.of(line), List.of(), null, null);
        assertEquals(42, detail.id());
        assertEquals(7, detail.customerId());
        assertEquals(200, detail.totalCents());
        assertEquals(List.of(line), detail.items());
        assertNull(detail.saga());
    }
}
