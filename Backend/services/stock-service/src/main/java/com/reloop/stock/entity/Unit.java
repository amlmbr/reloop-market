package com.reloop.stock.entity;

import java.time.OffsetDateTime;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import lombok.AccessLevel;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Generated;
import org.hibernate.generator.EventType;
import com.reloop.common.entity.DatabaseClock;
import org.hibernate.annotations.ColumnTransformer;
import org.hibernate.annotations.DynamicUpdate;

/**
 * Exemplaire traçable (extension A2) : PENDING_QC -> IN_STOCK -> RESERVED -> INSTALLED, ou REJECTED. Les transitions sont des méthodes métier ; le service charge
 * toujours l'exemplaire SOUS VERROU (SELECT … FOR NO KEY UPDATE) avant de les appeler, donc deux transitions concurrentes du même exemplaire se sérialisent.
 * `reservation_id` pointe une réservation du même schéma (FK en base). `product_id` est un identifiant externe (catalogue).
 * NB : un déclencheur SQL (release_unit_on_reservation_end) remet l'exemplaire en stock quand sa réservation est libérée ou expire : après ce chemin, l'exemplaire
 * se relit par projection (UnitRepository), jamais depuis cette entité déjà chargée.
 */
@Entity
@Table(name = "units")
@DynamicUpdate
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@EqualsAndHashCode(onlyExplicitlyIncluded = true)
public class Unit {
    @Id
    @EqualsAndHashCode.Include
    private UUID id;

    @Column(name = "product_id", nullable = false, updatable = false)
    private int productId;

    @Column(name = "warehouse_id", nullable = false, updatable = false)
    private long warehouseId;

    @Column(name = "serial_number", nullable = false, updatable = false)
    private String serialNumber;

    @Column(name = "status", nullable = false)
    private String status;

    @Column(name = "grade")
    private String grade;

    @Column(name = "origin", updatable = false)
    private String origin;

    @Column(name = "reservation_id")
    private UUID reservationId;

    @Column(name = "installed_on")
    private String installedOn;

    @Generated(event = EventType.INSERT)
    @Column(name = "received_at", insertable = false, updatable = false)
    private OffsetDateTime receivedAt;

    /** Horloge de la BASE (DatabaseClock) : valeur Java = marqueur seulement. */
    @ColumnTransformer(write = DatabaseClock.WRITE)
    @Column(name = "certified_at")
    private OffsetDateTime certifiedAt;

    /** Horloge de la BASE (DatabaseClock) : valeur Java = marqueur seulement. */
    @ColumnTransformer(write = DatabaseClock.WRITE)
    @Column(name = "installed_at")
    private OffsetDateTime installedAt;

    @Version
    @Column(name = "version", nullable = false)
    private Long version;

    private Unit(int productId, long warehouseId, String serialNumber, String origin) {
        this.id = UUID.randomUUID();
        this.productId = productId;
        this.warehouseId = warehouseId;
        this.serialNumber = serialNumber;
        this.origin = origin;
        this.status = "PENDING_QC";
    }

    public static Unit received(int productId, long warehouseId, String serialNumber, String origin) {
        return new Unit(productId, warehouseId, serialNumber, origin);
    }

    /** Contrôle réussi d'un exemplaire en attente : il entre au stock avec son grade. */
    public void certify(String grade) {
        this.status = "IN_STOCK";
        this.grade = grade;
        this.certifiedAt = OffsetDateTime.now();   // marqueur : la base écrit now()
    }

    /** Nouveau grade d'un exemplaire déjà en stock. */
    public void regrade(String grade) {
        this.grade = grade;
    }

    public void reject() {
        this.status = "REJECTED";
    }

    public void reserve(UUID reservationId) {
        this.status = "RESERVED";
        this.reservationId = reservationId;
    }

    public void install(String installedOn) {
        this.status = "INSTALLED";
        this.installedOn = installedOn;
        this.installedAt = OffsetDateTime.now();   // marqueur : la base écrit now()
    }
}
