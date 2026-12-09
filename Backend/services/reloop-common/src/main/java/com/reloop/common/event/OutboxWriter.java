package com.reloop.common.event;

import java.time.OffsetDateTime;
import java.util.Map;
import java.util.UUID;

import com.reloop.common.config.CorrelationFilter;
import org.slf4j.MDC;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/**
 * Outbox transactionnelle : l'événement est écrit dans la MÊME transaction que la donnée métier (appeler depuis une
 * méthode @Transactional). Un relais (incrément 4) le publie vers Kafka en at-least-once ; event_id sert à dédupliquer.
 * Enveloppe : Backend/contracts/events/envelope.v1.json. Aucun secret ni donnée personnelle dans le payload.
 */
@Component
public class OutboxWriter {
    private final JdbcClient jdbc;
    private final JsonMapper mapper;

    public OutboxWriter(JdbcClient jdbc, JsonMapper mapper) {
        this.jdbc = jdbc;
        this.mapper = mapper;
    }

    public UUID write(String eventType, String aggregateType, String aggregateId, Map<String, Object> payload) {
        UUID id = UUID.randomUUID();
        String corr = MDC.get(CorrelationFilter.MDC_KEY);
        jdbc.sql("""
                INSERT INTO outbox_events (event_id, event_type, schema_version, aggregate_type, aggregate_id, correlation_id,
                                           occurred_at, payload)
                VALUES (?, ?, 1, ?, ?, ?, ?, ?::jsonb)""")
                .params(id, eventType, aggregateType, aggregateId, corr == null ? "n/a" : corr, OffsetDateTime.now(), mapper.writeValueAsString(payload))
                .update();
        return id;
    }
}
