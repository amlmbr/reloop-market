package com.reloop.orders.repository;

import java.util.List;

import com.reloop.orders.entity.CustomerEmail;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** File des e-mails clients. */
public interface CustomerEmailRepository extends JpaRepository<CustomerEmail, CustomerEmail.Id> {
    /** À appeler DANS la transaction de l'événement : destinataire = e-mail de la fiche, langue = préférence du compte. Commandes de démonstration ignorées, rejeu sans effet. */
    @Modifying(flushAutomatically = true)
    @Query(value = "INSERT INTO customer_emails (order_id, kind, recipient, language) "
            + "SELECT o.id, :kind, cu.email, COALESCE(p.language, 'fr') FROM orders o JOIN customers cu ON cu.id = o.customer_id "
            + "LEFT JOIN user_preferences p ON p.auth_issuer = cu.auth_issuer AND p.auth_subject = cu.auth_subject "
            + "WHERE o.id = :orderId AND NOT o.is_synthetic ON CONFLICT (order_id, kind) DO NOTHING", nativeQuery = true)
    int enqueue(@Param("orderId") long orderId, @Param("kind") String kind);

    /** Copies envoyées à la boîte réelle depuis `since` (plafond horaire : une démonstration ne doit pas inonder une vraie boîte). */
    @Query(value = "SELECT count(*) FROM customer_emails WHERE real_status = 'SENT' AND real_sent_at >= :since", nativeQuery = true)
    long realSentSince(@Param("since") java.time.OffsetDateTime since);

    /** E-mails à envoyer, verrouillés : deux copies du service ne prennent jamais le même. */
    @Query(value = "SELECT * FROM customer_emails WHERE status = 'PENDING' AND next_attempt_at <= now() ORDER BY next_attempt_at LIMIT :limit FOR UPDATE SKIP LOCKED", nativeQuery = true)
    List<CustomerEmail> lockDue(@Param("limit") int limit);
}
