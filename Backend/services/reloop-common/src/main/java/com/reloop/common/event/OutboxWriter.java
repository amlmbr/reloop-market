package com.reloop.common.event;

import java.time.OffsetDateTime;
import java.util.Map;
import java.util.UUID;

import com.reloop.common.config.CorrelationFilter;
import com.reloop.common.entity.OutboxEvent;
import com.reloop.common.repository.OutboxEventRepository;
import lombok.RequiredArgsConstructor;
import org.slf4j.MDC;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/**
 * Outbox transactionnelle : l'événement est écrit dans la MÊME transaction que la donnée métier (appeler depuis une
 * méthode @Transactional). Un relais (incrément 4) le publie vers Kafka en at-least-once ; event_id sert à dédupliquer.
 * Enveloppe : Backend/contracts/events/envelope.v1.json. Aucun secret ni donnée personnelle dans le payload.
 */
@Component
@RequiredArgsConstructor
public class OutboxWriter {
    private final OutboxEventRepository repository;
    private final JsonMapper mapper;

    public UUID write(String eventType, String aggregateType, String aggregateId, Map<String, Object> payload) {
        UUID id = UUID.randomUUID();
        String corr = MDC.get(CorrelationFilter.MDC_KEY);
        repository.save(new OutboxEvent(id, eventType, aggregateType, aggregateId, corr == null ? "n/a" : corr, OffsetDateTime.now(), mapper.writeValueAsString(payload)));
        return id;
    }
}
