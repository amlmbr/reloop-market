package com.reloop.common.exception;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;

import org.junit.jupiter.api.Test;
import org.springframework.http.ResponseEntity;

/** Le corps d'erreur commun (schéma Problem du contrat) : statut, code, titre, détail facultatif, jamais de pile d'appel. */
class ProblemsTest {

    @Test
    void bodyCarriesStatusCodeTitleAndDetail() {
        Map<String, Object> body = Problems.body(409, "CONFLICT", "déjà réservé");
        assertEquals(409, body.get("status"));
        assertEquals("CONFLICT", body.get("code"));
        assertEquals("Conflict", body.get("title"));
        assertEquals("déjà réservé", body.get("detail"));
        assertTrue(body.containsKey("correlation_id"));
    }

    @Test
    void detailIsOmittedWhenAbsent() {
        assertFalse(Problems.body(404, "NOT_FOUND", null).containsKey("detail"));
    }

    @Test
    void responseUsesTheProblemMediaTypeAndTheGivenStatus() {
        ResponseEntity<Map<String, Object>> r = Problems.response(422, "VALIDATION_ERROR", "page ≥ 1");
        assertEquals(422, r.getStatusCode().value());
        assertEquals(Problems.PROBLEM, r.getHeaders().getContentType());
    }
}
