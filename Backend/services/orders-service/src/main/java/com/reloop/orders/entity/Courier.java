package com.reloop.orders.entity;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/**
 * Livreur : profil métier (zones desservies = codes de département, capacité en missions actives, disponibilité DÉCLARÉE) lié à une identité Keycloak par (issuer, sujet).
 * Les affectations concurrentes se disputent sa capacité : le service le charge SOUS VERROU (SELECT … FOR NO KEY UPDATE) avant de compter ses missions.
 */
@Entity
@Table(name = "couriers")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Courier {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "id")
    private Long id;

    @Column(name = "identity_issuer", updatable = false)
    private String identityIssuer;

    @Column(name = "identity_subject", updatable = false)
    private String identitySubject;

    @Column(name = "display_name", nullable = false, updatable = false)
    private String displayName;

    @Column(name = "phone", updatable = false)
    private String phone;

    @JdbcTypeCode(SqlTypes.ARRAY)
    @Column(name = "zones", nullable = false, updatable = false, columnDefinition = "text[]")
    private List<String> zones = new ArrayList<>();

    @Column(name = "capacity", nullable = false, updatable = false)
    private int capacity;

    @Column(name = "active", nullable = false)
    private boolean active;

    @Column(name = "available", nullable = false)
    private boolean available;

    @Version
    @Column(name = "version", nullable = false)
    private Long version;

    /** Tenu par le déclencheur touch_updated_at (ou par les UPDATE de disponibilité) ; lecture seule. */
    @Column(name = "updated_at", insertable = false, updatable = false)
    private OffsetDateTime updatedAt;

    public Courier(String identityIssuer, String identitySubject, String displayName, String phone, List<String> zones, int capacity) {
        this.identityIssuer = identityIssuer;
        this.identitySubject = identitySubject;
        this.displayName = displayName;
        this.phone = phone;
        this.zones = new ArrayList<>(zones);
        this.capacity = capacity;
        this.active = true;
        this.available = false;
    }
}
