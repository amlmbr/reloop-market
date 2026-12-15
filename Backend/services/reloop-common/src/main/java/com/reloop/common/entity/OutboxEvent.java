package com.reloop.common.entity;

import java.time.OffsetDateTime;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.PostLoad;
import jakarta.persistence.PostPersist;
import jakarta.persistence.Table;
import jakarta.persistence.Transient;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;
import org.springframework.data.domain.Persistable;

/**
 * Ligne de `outbox_events` (une table par schéma de service). Écrite dans la MÊME transaction que la donnée métier ; le relais Kafka
 * (Backend/data/outbox-relay) lit puis renseigne `published_at` / `publish_attempts` : ces colonnes ne sont donc pas mappées ici.
 * L'identifiant est attribué par l'application : {@link Persistable} évite le SELECT préalable que Spring Data ferait avant l'INSERT.
 */
@Entity
@Table(name = "outbox_events")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class OutboxEvent implements Persistable<UUID> {
    @Id
    @Column(name = "event_id", nullable = false, updatable = false)
    private UUID id;

    @Column(name = "event_type", nullable = false, updatable = false)
    private String eventType;

    @Column(name = "schema_version", nullable = false, updatable = false)
    private int schemaVersion;

    @Column(name = "aggregate_type", nullable = false, updatable = false)
    private String aggregateType;

    @Column(name = "aggregate_id", nullable = false, updatable = false)
    private String aggregateId;

    @Column(name = "correlation_id", nullable = false, updatable = false)
    private String correlationId;

    @Column(name = "occurred_at", nullable = false, updatable = false)
    private OffsetDateTime occurredAt;

    /** Document JSON (jsonb) déjà sérialisé par l'appelant. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "payload", nullable = false, updatable = false, columnDefinition = "jsonb")
    private String payload;

    @Transient
    private boolean persisted;

    public OutboxEvent(UUID id, String eventType, String aggregateType, String aggregateId, String correlationId, OffsetDateTime occurredAt, String payloadJson) {
        this.id = id;
        this.eventType = eventType;
        this.schemaVersion = 1;
        this.aggregateType = aggregateType;
        this.aggregateId = aggregateId;
        this.correlationId = correlationId;
        this.occurredAt = occurredAt;
        this.payload = payloadJson;
    }

    @Override
    public boolean isNew() {
        return !persisted;
    }

    @PostLoad
    @PostPersist
    void markPersisted() {
        this.persisted = true;
    }
}
