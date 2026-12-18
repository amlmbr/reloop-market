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

/** E-mail dû à un client pour une commande (file d'envoi) : créé par requête native, lu et marqué par l'expéditeur. */
@Entity
@Table(name = "customer_emails")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CustomerEmail {
    @EmbeddedId
    private Id id;

    @Column(name = "recipient", nullable = false, updatable = false)
    private String recipient;

    @Column(name = "language", nullable = false, updatable = false)
    private String language;

    @Column(name = "status", nullable = false)
    private String status;

    @Column(name = "attempts", nullable = false)
    private int attempts;

    @Column(name = "next_attempt_at", nullable = false)
    private OffsetDateTime nextAttemptAt;

    @Column(name = "sent_at")
    private OffsetDateTime sentAt;

    @Column(name = "last_error")
    private String lastError;

    @Column(name = "real_status")
    private String realStatus;

    @Column(name = "real_sent_at")
    private OffsetDateTime realSentAt;

    public void realCopy(String status, OffsetDateTime now) {
        realStatus = status;
        realSentAt = "SENT".equals(status) ? now : null;
    }

    public void sent(OffsetDateTime now) {
        status = "SENT";
        sentAt = now;
        attempts++;
        lastError = null;
    }

    /** Échec : nouvel essai plus tard (30 s, 60 s… 10 min au plus), abandon après 8 essais. */
    public void failed(String error, OffsetDateTime now) {
        attempts++;
        lastError = error;
        if (attempts >= 8) {
            status = "FAILED";
        } else {
            nextAttemptAt = now.plusSeconds(Math.min(30L << (attempts - 1), 600));
        }
    }

    @Embeddable
    @Getter
    @EqualsAndHashCode
    @NoArgsConstructor(access = AccessLevel.PROTECTED)
    @AllArgsConstructor
    public static class Id implements Serializable {
        @Column(name = "order_id")
        private Long orderId;

        @Column(name = "kind")
        private String kind;
    }
}
