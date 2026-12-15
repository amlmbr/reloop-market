package com.reloop.orders.repository;

import java.util.List;

import com.reloop.orders.entity.DeliveryIncident;
import org.springframework.data.jpa.repository.JpaRepository;

/** Incidents de livraison (ajout seulement). */
public interface DeliveryIncidentRepository extends JpaRepository<DeliveryIncident, Long> {
    List<DeliveryIncident> findByShipmentIdOrderByCreatedAtAscIdAsc(long shipmentId);
}
