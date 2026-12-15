package com.reloop.payment.entity;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import jakarta.persistence.CascadeType;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.OneToMany;
import jakarta.persistence.OrderBy;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import lombok.AccessLevel;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.NoArgsConstructor;
import com.reloop.common.entity.DatabaseClock;
import org.hibernate.annotations.ColumnTransformer;
import org.hibernate.annotations.DynamicUpdate;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/**
 * Paiement d'une commande (table payments, UNE ligne par commande : UNIQUE order_id). Racine d'agrégat : ses tentatives lui appartiennent (cascade PERSIST/MERGE,
 * jamais de suppression). Les changements d'état passent par des méthodes métier, pas par des setters ; le service charge toujours la ligne SOUS VERROU
 * (SELECT … FOR UPDATE) avant de la modifier. `updated_at` est tenu par le déclencheur de la base ; aucune donnée de carte n'existe dans le modèle.
 */
@Entity
@Table(name = "payments")
@DynamicUpdate
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@EqualsAndHashCode(onlyExplicitlyIncluded = true)
public class Payment {
    @Id
    @EqualsAndHashCode.Include
    private UUID id;

    @Column(name = "order_id", nullable = false, updatable = false)
    private long orderId;

    @Column(name = "amount_cents", nullable = false, updatable = false)
    private long amountCents;

    @Column(name = "currency", nullable = false, updatable = false, length = 3, columnDefinition = "char(3)")
    @JdbcTypeCode(SqlTypes.CHAR)
    private String currency;

    @Column(name = "status", nullable = false)
    private String status;

    @Column(name = "provider", nullable = false, updatable = false)
    private String provider;

    @Column(name = "provider_reference")
    private String providerReference;

    @Column(name = "checkout_session_id")
    private String checkoutSessionId;

    @Column(name = "checkout_url")
    private String checkoutUrl;

    @Column(name = "checkout_expires_at")
    private Instant checkoutExpiresAt;

    /** Horloge de la BASE (DatabaseClock) : valeur Java = marqueur seulement. */
    @ColumnTransformer(write = DatabaseClock.WRITE)
    @Column(name = "refunded_at")
    private OffsetDateTime refundedAt;

    @Column(name = "refund_reference")
    private String refundReference;

    @Column(name = "refund_reason")
    private String refundReason;

    /** Compteur de version de la ligne (colonne `version`, valeur 0 à la création) : chaque écriture l'incrémente. */
    @Version
    @Column(name = "version", nullable = false)
    private Long version;

    @OneToMany(mappedBy = "payment", fetch = FetchType.LAZY, cascade = {CascadeType.PERSIST, CascadeType.MERGE})
    @OrderBy("attemptNo ASC")
    private List<PaymentAttempt> attempts = new ArrayList<>();

    private Payment(UUID id, long orderId, long amountCents, String currency, String provider) {
        this.id = id;
        this.orderId = orderId;
        this.amountCents = amountCents;
        this.currency = currency;
        this.provider = provider;
        this.status = "PENDING";
    }

    public static Payment pending(long orderId, long amountCents, String currency, String provider) {
        return new Payment(UUID.randomUUID(), orderId, amountCents, currency, provider);
    }

    // ---- tentatives ---------------------------------------------------------------------------------------------
    /** Numéro de la prochaine tentative (le paiement est verrouillé : personne d'autre n'en ajoute). */
    public int nextAttemptNo() {
        return attempts.stream().mapToInt(PaymentAttempt::getAttemptNo).max().orElse(0) + 1;
    }

    public PaymentAttempt addAttempt(int attemptNo, String idemKey) {
        PaymentAttempt attempt = new PaymentAttempt(this, attemptNo, idemKey);
        attempts.add(attempt);
        return attempt;
    }

    /** Tentative encore en attente du fournisseur (la plus récente). */
    public Optional<PaymentAttempt> pendingAttempt() {
        return latestWithStatus("PENDING");
    }

    /** Dernière tentative au résultat inconnu (réponse perdue). */
    public Optional<PaymentAttempt> unknownAttempt() {
        return latestWithStatus("UNKNOWN");
    }

    private Optional<PaymentAttempt> latestWithStatus(String wanted) {
        return attempts.stream().filter(a -> wanted.equals(a.getStatus())).max(Comparator.comparingInt(PaymentAttempt::getAttemptNo));
    }

    // ---- états --------------------------------------------------------------------------------------------------
    /** Nouvelle tentative après un refus : retour à PENDING, l'ancienne page de paiement est oubliée. */
    public void restartAfterDecline() {
        this.status = "PENDING";
        this.checkoutSessionId = null;
        this.checkoutUrl = null;
        this.checkoutExpiresAt = null;
    }

    public void recordOutcome(String outcome, String providerReference) {
        this.status = outcome;
        this.providerReference = providerReference;
    }

    /** SUCCEEDED -> REFUNDED, une seule fois. Faux (rien n'est modifié) si le paiement n'était pas à l'état SUCCEEDED. */
    public boolean refund(String reference, String reason) {
        if (!"SUCCEEDED".equals(status)) return false;
        this.status = "REFUNDED";
        this.refundedAt = OffsetDateTime.now();   // marqueur : la base écrit now()
        this.refundReference = reference;
        this.refundReason = reason;
        return true;
    }

    /** Enregistre la page de paiement du fournisseur (une seule à la fois : la précédente est remplacée quand elle a expiré). */
    public void attachCheckoutSession(String sessionId, String url, Instant expiresAt) {
        this.checkoutSessionId = sessionId;
        this.checkoutUrl = url;
        this.checkoutExpiresAt = expiresAt;
    }

    /** Vrai si la page de paiement enregistrée reste valable au moins `marginSeconds` secondes. */
    public boolean hasCheckoutValidFor(long marginSeconds, Instant now) {
        return checkoutUrl != null && checkoutExpiresAt != null && checkoutExpiresAt.isAfter(now.plusSeconds(marginSeconds));
    }
}
