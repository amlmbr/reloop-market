package com.reloop.payment.client;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** Lecture minimale d'un événement Stripe : son type et l'identifiant de la session concernée (`data.object.id`). */
public final class StripeEvents {
    private static final JsonMapper JSON = JsonMapper.builder().build();

    private StripeEvents() {}

    public static String type(String payload) {
        return read(payload).path("type").asText(null);
    }

    public static String sessionId(String payload) {
        JsonNode obj = read(payload).path("data").path("object");
        return "checkout.session".equals(obj.path("object").asText(null)) ? obj.path("id").asText(null) : null;
    }

    private static JsonNode read(String payload) {
        try {
            return JSON.readTree(payload);
        } catch (JacksonException e) {
            return JSON.createObjectNode();
        }
    }
}
