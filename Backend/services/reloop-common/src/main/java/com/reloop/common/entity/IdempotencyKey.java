package com.reloop.common.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/**
 * Ligne de `idempotency_keys` : (scope, acteur, clé) + empreinte SHA-256 du corps + état + réponse mémorisée. Les écritures passent par les requêtes
 * ciblées de {@code IdempotencyKeyRepository} (insertion atomique ON CONFLICT DO NOTHING, mises à jour conditionnelles à l'état) : l'entité sert surtout à lire.
 */
@Entity
@Table(name = "idempotency_keys")
@IdClass(IdempotencyKeyId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class IdempotencyKey {
    @Id
    @Column(name = "scope", nullable = false)
    private String scope;

    @Id
    @Column(name = "actor", nullable = false)
    private String actor;

    @Id
    @Column(name = "idem_key", nullable = false)
    private String key;

    @Column(name = "request_hash", nullable = false, length = 64, columnDefinition = "char(64)")
    @JdbcTypeCode(SqlTypes.CHAR)
    private String requestHash;

    @Column(name = "state", nullable = false)
    private String state;

    @Column(name = "response_status")
    private Integer responseStatus;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "response_body", columnDefinition = "jsonb")
    private String responseBody;

    @Column(name = "expires_at", nullable = false)
    private OffsetDateTime expiresAt;
}
