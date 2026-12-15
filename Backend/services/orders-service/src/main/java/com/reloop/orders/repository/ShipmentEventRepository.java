package com.reloop.orders.repository;

import java.util.List;

import com.reloop.orders.entity.ShipmentEvent;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/** Évènements de livraison (ajout seulement). */
public interface ShipmentEventRepository extends JpaRepository<ShipmentEvent, Long> {

    List<ShipmentEvent> findByShipmentIdOrderByOccurredAtAscIdAsc(long shipmentId);

    /** Étapes visibles du CLIENT d'une commande (jamais le nom du livreur) : filtrées par type, du plus ancien au plus récent. */
    @Query("SELECT e FROM ShipmentEvent e WHERE e.shipment.order.id = :orderId AND e.eventType IN :types ORDER BY e.occurredAt, e.id")
    List<ShipmentEvent> findByOrderAndTypes(@Param("orderId") long orderId, @Param("types") List<String> types);

    @Query("SELECT COUNT(e) > 0 FROM ShipmentEvent e WHERE e.shipment.id = :shipmentId AND e.idemKey = :key")
    boolean existsByKey(@Param("shipmentId") long shipmentId, @Param("key") String key);

    /**
     * SQL explicite conservé : `INSERT … ON CONFLICT DO NOTHING` ; l'index unique (envoi, clé d'idempotence) est l'arbitre qui rend chaque action rejouable sans second
     * évènement. Renvoie 1 si l'évènement est nouveau, 0 si la clé avait déjà joué.
     */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = """
            INSERT INTO shipment_events (shipment_id, event_type, from_status, to_status, actor, actor_role, courier_id, reason, idem_key, details, correlation_id)
            VALUES (:shipmentId, :type, :fromStatus, :toStatus, :actor, :role, :courierId, :reason, :key, CAST(:details AS jsonb), :correlation) ON CONFLICT DO NOTHING""",
            nativeQuery = true)
    int append(@Param("shipmentId") long shipmentId, @Param("type") String type, @Param("fromStatus") String fromStatus, @Param("toStatus") String toStatus,
               @Param("actor") String actor, @Param("role") String role, @Param("courierId") Long courierId, @Param("reason") String reason, @Param("key") String key,
               @Param("details") String detailsJson, @Param("correlation") String correlation);

    /** Évènement du chemin historique (expédition directe, annulation) retrouvé par la COMMANDE, sans passer par le service de livraison. */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = """
            INSERT INTO shipment_events (shipment_id, event_type, from_status, to_status, actor, actor_role, courier_id, reason)
            SELECT s.id, :type, :fromStatus, :toStatus, :actor, :role, :courierId, :reason FROM shipments s WHERE s.order_id = :orderId""", nativeQuery = true)
    int appendForOrder(@Param("orderId") long orderId, @Param("type") String type, @Param("fromStatus") String fromStatus, @Param("toStatus") String toStatus,
                       @Param("actor") String actor, @Param("role") String role, @Param("courierId") Long courierId, @Param("reason") String reason);
}
