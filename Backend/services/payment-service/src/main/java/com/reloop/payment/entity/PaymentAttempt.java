package com.reloop.payment.entity;

import java.time.OffsetDateTime;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.NoArgsConstructor;
import com.reloop.common.entity.DatabaseClock;
import org.hibernate.annotations.ColumnTransformer;
import org.hibernate.annotations.DynamicUpdate;

/**
 * Tentative de paiement (table payment_attempts). Une répétition TECHNIQUE (même clé d'idempotence) retombe sur la même ligne ; une nouvelle tentative après refus
 * est une nouvelle ligne `business_retry`. L'index unique « une seule tentative réussie par paiement » est le garde-fou final contre le double paiement.
 */
@Entity
@Table(name = "payment_attempts")
@DynamicUpdate
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@EqualsAndHashCode(onlyExplicitlyIncluded = true)
public class PaymentAttempt {
    @Id
    @EqualsAndHashCode.Include
    private UUID id;

    /** Le paiement est dans le même schéma : relation locale, chargée seulement à la demande. */
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "payment_id", nullable = false, updatable = false)
    private Payment payment;

    @Column(name = "attempt_no", nullable = false, updatable = false)
    private int attemptNo;

    @Column(name = "idem_key", nullable = false, updatable = false)
    private String idemKey;

    @Column(name = "is_business_retry", nullable = false, updatable = false)
    private boolean businessRetry;

    @Column(name = "status", nullable = false)
    private String status;

    @Column(name = "provider_reference")
    private String providerReference;

    @Column(name = "decline_reason")
    private String declineReason;

    /** Horloge de la BASE (DatabaseClock) : valeur Java = marqueur seulement. */
    @ColumnTransformer(write = DatabaseClock.WRITE)
    @Column(name = "completed_at")
    private OffsetDateTime completedAt;

    /** Créée par {@link Payment#addAttempt} : une tentative n'existe jamais sans son paiement. */
    PaymentAttempt(Payment payment, int attemptNo, String idemKey) {
        this.id = UUID.randomUUID();
        this.payment = payment;
        this.attemptNo = attemptNo;
        this.idemKey = idemKey;
        this.businessRetry = attemptNo > 1;
        this.status = "PENDING";
    }

    /** Clôt la tentative ; un résultat UNKNOWN (réponse perdue) n'est pas terminé : `completed_at` reste vide. */
    public void complete(String outcome, String providerReference, String declineReason) {
        this.status = outcome;
        this.providerReference = providerReference;
        this.declineReason = declineReason;
        this.completedAt = "UNKNOWN".equals(outcome) ? null : OffsetDateTime.now();   // marqueur : la base écrit now()
    }
}
