package com.reloop.orders.client;

import java.util.LinkedHashMap;
import java.util.Map;

import com.reloop.orders.config.DownstreamProperties;
import com.reloop.orders.exception.TransientFailure;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import tools.jackson.databind.json.JsonMapper;

/** Jeton TECHNIQUE d'orders-service (Client Credentials, client reloop-orders-service). Court, mis en cache jusqu'à 30 s avant expiration. */
@Component
public class ServiceTokenProvider {
    private final DownstreamProperties props;
    private final JsonMapper mapper;
    private final RestClient rest;
    private String token;
    private long expiresAtMillis;

    public ServiceTokenProvider(DownstreamProperties props, JsonMapper mapper) {
        this.props = props;
        this.mapper = mapper;
        this.rest = RestClient.builder().defaultStatusHandler(HttpStatusCode::isError, (q, r) -> { }).build();
    }

    public synchronized String get() {
        if (token != null && System.currentTimeMillis() < expiresAtMillis - 30_000) return token;
        MultiValueMap<String, String> form = new LinkedMultiValueMap<>();
        form.add("grant_type", "client_credentials");
        form.add("client_id", props.clientId());
        form.add("client_secret", props.clientSecret());
        try {
            var r = rest.post().uri(props.tokenUrl()).contentType(MediaType.APPLICATION_FORM_URLENCODED).body(form).retrieve().toEntity(String.class);
            if (r.getStatusCode().isError() || r.getBody() == null) throw new TransientFailure("jeton technique indisponible (HTTP " + r.getStatusCode().value() + ")");
            @SuppressWarnings("unchecked") Map<String, Object> m = mapper.readValue(r.getBody(), Map.class);
            token = String.valueOf(m.get("access_token"));
            expiresAtMillis = System.currentTimeMillis() + ((Number) m.get("expires_in")).longValue() * 1000;
            return token;
        } catch (ResourceAccessException e) {
            throw new TransientFailure("jeton technique indisponible : " + e.getMessage());
        }
    }

    /** En-têtes d'un appel de service à service : jeton technique, traçabilité « pour le compte de » (jamais une identité) et clé d'idempotence. */
    public Map<String, String> headers(String onBehalfOf, String idemKey) {
        Map<String, String> h = new LinkedHashMap<>();
        h.put("Authorization", "Bearer " + get());
        if (onBehalfOf != null) h.put("X-On-Behalf-Of", onBehalfOf); // traçabilité : jamais utilisé comme identité par les services
        if (idemKey != null) h.put("Idempotency-Key", idemKey);
        return h;
    }
}
