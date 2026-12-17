package com.reloop.orders.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Embeddable;
import jakarta.persistence.EmbeddedId;
import jakarta.persistence.Entity;
import jakarta.persistence.Table;
import java.io.Serializable;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.AllArgsConstructor;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** Préférences personnelles d'un compte de connexion, identifié par le couple (iss, sub) de son jeton. */
@Entity
@Table(name = "user_preferences")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
public class UserPreferences {
    @EmbeddedId
    private Id id;

    @Column(name = "language", nullable = false)
    private String language;

    @Column(name = "theme", nullable = false)
    private String theme;

    @Column(name = "updated_at", nullable = false)
    private OffsetDateTime updatedAt;

    @Embeddable
    @Getter
    @EqualsAndHashCode
    @NoArgsConstructor(access = AccessLevel.PROTECTED)
    @AllArgsConstructor
    public static class Id implements Serializable {
        @Column(name = "auth_issuer")
        private String issuer;
        @Column(name = "auth_subject")
        private String subject;
    }
}
