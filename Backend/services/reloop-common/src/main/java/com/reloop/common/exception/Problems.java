package com.reloop.common.exception;

import java.util.LinkedHashMap;
import java.util.Map;

import com.reloop.common.config.CorrelationFilter;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;

/** Fabrique du corps d'erreur commun (contrat : schéma Problem). Jamais de détail interne ni de pile d'appel. */
public final class Problems {
    public static final MediaType PROBLEM = MediaType.parseMediaType("application/problem+json");

    private Problems() {}

    public static Map<String, Object> body(int status, String code, String detail) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("status", status);
        m.put("code", code);
        m.put("title", HttpStatus.valueOf(status).getReasonPhrase());
        if (detail != null) m.put("detail", detail);
        m.put("correlation_id", MDC.get(CorrelationFilter.MDC_KEY));
        return m;
    }

    public static ResponseEntity<Map<String, Object>> response(int status, String code, String detail) {
        return ResponseEntity.status(status).contentType(PROBLEM).body(body(status, code, detail));
    }
}
