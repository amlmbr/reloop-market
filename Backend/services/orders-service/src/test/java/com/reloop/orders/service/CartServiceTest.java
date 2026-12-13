package com.reloop.orders.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.util.List;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.OrderLineRequest;
import org.junit.jupiter.api.Test;

/** Résumé d'un panier (ADR-039) : lignes et unités comptées, panier vide accepté, doublon refusé. Sans base ni réseau. */
class CartServiceTest {
    @Test
    void countsLinesAndUnits() {
        CartService.Summary s = CartService.summarize(List.of(new OrderLineRequest(1, 2), new OrderLineRequest(7, 5)));
        assertEquals(2, s.items());
        assertEquals(7L, s.units());
    }

    @Test
    void anEmptyCartMeansTheCartWasEmptied() {
        CartService.Summary s = CartService.summarize(List.of());
        assertEquals(0, s.items());
        assertEquals(0L, s.units());
    }

    @Test
    void aProductMayAppearOnlyOnce() {
        ApiException e = assertThrows(ApiException.class, () -> CartService.summarize(List.of(new OrderLineRequest(3, 1), new OrderLineRequest(3, 2))));
        assertEquals(422, e.status());
    }
}
