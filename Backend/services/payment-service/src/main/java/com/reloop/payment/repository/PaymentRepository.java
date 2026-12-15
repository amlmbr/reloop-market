package com.reloop.payment.repository;

import java.util.Optional;
import java.util.UUID;

import com.reloop.payment.entity.Payment;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Paiements (schéma `payments`, seul propriétaire : payment-service). Les transactions sont ouvertes par la couche services. */
public interface PaymentRepository extends JpaRepository<Payment, UUID> {

    /** Verrou de ligne (SELECT … FOR UPDATE) : deux demandes concurrentes pour la même commande sont sérialisées. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("SELECT p FROM Payment p WHERE p.orderId = :orderId")
    Optional<Payment> lockByOrderId(@Param("orderId") long orderId);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("SELECT p FROM Payment p WHERE p.id = :id")
    Optional<Payment> lockById(@Param("id") UUID id);

    @Query("SELECT p.id FROM Payment p WHERE p.orderId = :orderId")
    Optional<UUID> findIdByOrderId(@Param("orderId") long orderId);

    @Query("SELECT p.id FROM Payment p WHERE p.checkoutSessionId = :sessionId")
    Optional<UUID> findIdByCheckoutSessionId(@Param("sessionId") String sessionId);
}
