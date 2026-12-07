package com.reloop.orders.client;

import java.util.Map;

/** Réponse d'un service appelé : code HTTP et corps JSON déjà décodé (vide si le corps n'est pas un objet JSON). */
public record DownstreamResponse(int status, Map<String, Object> body) {
    public String str(String key) {
        Object v = body.get(key);
        return v == null ? null : String.valueOf(v);
    }
}
