package com.reloop.common.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

/** Empreinte d'une requête (idempotence) : stable quel que soit l'ordre des clés, sensible au contenu. Aucune base : seul le calcul d'empreinte est exercé. */
class IdempotencyServiceTest {
    private final IdempotencyService service = new IdempotencyService(null, JsonMapper.builder().build(), null);

    @Test
    void hashIgnoresTheOrderOfKeys() {
        Map<String, Object> a = new LinkedHashMap<>();
        a.put("customer_id", 7);
        a.put("items", List.of(Map.of("product_id", 1001, "quantity", 2)));
        Map<String, Object> b = new LinkedHashMap<>();
        b.put("items", List.of(Map.of("quantity", 2, "product_id", 1001)));
        b.put("customer_id", 7);
        assertEquals(service.hash(a), service.hash(b));
    }

    @Test
    void hashChangesWhenTheBodyChanges() {
        assertNotEquals(service.hash(Map.of("quantity", 2)), service.hash(Map.of("quantity", 3)));
    }

    @Test
    void hashIsASha256HexDigest() {
        String h = service.hash(Map.of("a", 1));
        assertEquals(64, h.length());
        assertTrue(h.matches("[0-9a-f]{64}"));
    }
}
