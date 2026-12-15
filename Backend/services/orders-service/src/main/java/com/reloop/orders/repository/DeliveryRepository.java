package com.reloop.orders.repository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

import com.reloop.orders.dto.DeliveryResponse;
import com.reloop.orders.entity.Courier;
import com.reloop.orders.entity.Shipment;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/**
 * Livraison, côté ENVOI : lecture (liste filtrée, compteurs, détail) et transitions. Chaque transition est un UPDATE conditionnel à l'état attendu : un perdant concurrent
 * obtient 0 ligne et le service répond 409. Les lectures d'un envoi seul sont des projections (relues en base) ; la liste paginée est une Specification avec jointures
 * chargées d'un coup (commande, client, livreur), sans requête par ligne.
 */
public interface DeliveryRepository extends JpaRepository<Shipment, Long>, JpaSpecificationExecutor<Shipment> {
    String VIEW = "SELECT new com.reloop.orders.dto.DeliveryResponse(s.id, o.id, s.ticketNumber, s.status, o.status, c.id, c.displayName, cu.companyName, cu.city, cu.postalCode, "
            + "left(cu.postalCode, 2), (SELECT CAST(COALESCE(SUM(l.quantity), 0) AS integer) FROM ShipmentLine l WHERE l.shipment = s), s.attempts, s.issuedAt, s.readyAt, "
            + "s.assignedAt, s.pickedUpAt, s.inDeliveryAt, s.deliveredAt, s.version) FROM Shipment s JOIN s.order o JOIN o.customer cu LEFT JOIN s.courier c";

    @Query(VIEW + " WHERE s.id = :id")
    Optional<DeliveryResponse> findResponse(@Param("id") long id);

    @Query(VIEW + " WHERE o.id = :orderId")
    Optional<DeliveryResponse> findResponseByOrder(@Param("orderId") long orderId);

    /** SQL explicite conservé : verrouille la livraison (FOR UPDATE) pour la durée de la transaction : deux actions simultanées sur la même livraison se sérialisent. */
    @Query(value = "SELECT id FROM shipments WHERE id = :id FOR UPDATE", nativeQuery = true)
    Optional<Long> lock(@Param("id") long id);

    /** Compteurs réels par état (sur l'ensemble des envois). */
    @Query("SELECT s.status AS status, COUNT(s) AS total FROM Shipment s GROUP BY s.status")
    List<StateCount> countByState();

    /** Quantité totale à livrer des envois d'une page (une seule requête pour toute la page). */
    @Query("SELECT l.shipment.id AS shipmentId, SUM(l.quantity) AS quantity FROM ShipmentLine l WHERE l.shipment.id IN :ids GROUP BY l.shipment.id")
    List<QuantityOfShipment> quantitiesOf(@Param("ids") Collection<Long> ids);

    /** Missions actives de plusieurs livreurs (une seule requête). */
    @Query("SELECT s.courier.id AS courierId, COUNT(s) AS total FROM Shipment s WHERE s.courier.id IN :courierIds AND s.status IN ('ASSIGNED','PICKED_UP','IN_DELIVERY','FAILED_ATTEMPT') GROUP BY s.courier.id")
    List<LoadOfCourier> loadsOf(@Param("courierIds") Collection<Long> courierIds);

    /** Missions qui occupent la capacité d'un livreur. */
    @Query("SELECT COUNT(s) FROM Shipment s WHERE s.courier.id = :courierId AND s.status IN ('ASSIGNED','PICKED_UP','IN_DELIVERY','FAILED_ATTEMPT')")
    int load(@Param("courierId") long courierId);

    @Query("SELECT s.deliveredTo AS deliveredTo, s.proofNote AS proofNote, s.returnQc AS returnQc, s.returnNote AS returnNote FROM Shipment s WHERE s.id = :id")
    Optional<Proof> findProof(@Param("id") long id);

    // ---- transitions : chacune est gardée par l'état attendu (un perdant concurrent obtient 0 ligne) ---------------------------------------------
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'READY', s.readyAt = CURRENT_TIMESTAMP, s.version = s.version + 1 WHERE s.id = :id AND s.status = 'TICKET_ISSUED' AND s.cancelRequestedAt IS NULL")
    int markReady(@Param("id") long id);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'ASSIGNED', s.courier = :courier, s.assignedAt = CURRENT_TIMESTAMP, s.version = s.version + 1 WHERE s.id = :id AND s.status = 'READY' AND s.courier IS NULL")
    int assign(@Param("id") long id, @Param("courier") Courier courier);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.courier = :toCourier, s.assignedAt = CURRENT_TIMESTAMP, s.version = s.version + 1 WHERE s.id = :id AND s.status = 'ASSIGNED' AND s.courier.id = :fromCourier")
    int reassign(@Param("id") long id, @Param("fromCourier") long fromCourier, @Param("toCourier") Courier toCourier);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'READY', s.courier = NULL, s.assignedAt = NULL, s.version = s.version + 1 WHERE s.id = :id AND s.status = 'ASSIGNED'")
    int unassign(@Param("id") long id);

    /** Début de tournée : depuis PICKED_UP, ou nouvelle tentative depuis FAILED_ATTEMPT (plafond contrôlé par le service). */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'IN_DELIVERY', s.inDeliveryAt = CURRENT_TIMESTAMP, s.version = s.version + 1 WHERE s.id = :id AND s.status IN ('PICKED_UP','FAILED_ATTEMPT')")
    int startDelivery(@Param("id") long id);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'FAILED_ATTEMPT', s.attempts = s.attempts + 1, s.version = s.version + 1 WHERE s.id = :id AND s.status = 'IN_DELIVERY' AND s.attempts < 3")
    int failAttempt(@Param("id") long id);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'RETURNING', s.returnStartedAt = CURRENT_TIMESTAMP, s.version = s.version + 1 WHERE s.id = :id AND s.status IN ('PICKED_UP','FAILED_ATTEMPT')")
    int startReturn(@Param("id") long id);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'RETURNED', s.returnedAt = CURRENT_TIMESTAMP, s.returnQc = :qc, s.returnNote = :note, s.version = s.version + 1 WHERE s.id = :id AND s.status = 'RETURNING'")
    int receiveReturn(@Param("id") long id, @Param("qc") String qc, @Param("note") String note);

    /** Preuve de livraison : appelée après le passage à DELIVERED (même transaction). */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.deliveredTo = :receivedBy, s.proofNote = :note, s.version = s.version + 1 WHERE s.id = :id")
    int recordProof(@Param("id") long id, @Param("receivedBy") String receivedBy, @Param("note") String note);

    /** Adresse de livraison de la commande (celle du client commercial) : les parties sont assemblées par le mapper. */
    @Query("SELECT cu.addressLine1 AS addressLine1, cu.postalCode AS postalCode, cu.city AS city, cu.countryCode AS countryCode FROM CustomerOrder o JOIN o.customer cu WHERE o.id = :orderId")
    Optional<Address> findAddress(@Param("orderId") long orderId);

    interface Address {
        String getAddressLine1();
        String getPostalCode();
        String getCity();
        String getCountryCode();
    }

    interface StateCount {
        String getStatus();
        long getTotal();
    }

    interface QuantityOfShipment {
        long getShipmentId();
        long getQuantity();
    }

    interface LoadOfCourier {
        long getCourierId();
        long getTotal();
    }

    interface Proof {
        String getDeliveredTo();
        String getProofNote();
        String getReturnQc();
        String getReturnNote();
    }
}
