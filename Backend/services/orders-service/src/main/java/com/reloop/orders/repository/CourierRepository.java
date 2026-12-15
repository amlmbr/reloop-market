package com.reloop.orders.repository;

import java.util.List;
import java.util.Optional;

import com.reloop.orders.dto.CourierResponse;
import com.reloop.orders.entity.Courier;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/** Livreurs (table couriers). Les transactions sont ouvertes par la couche services. */
public interface CourierRepository extends JpaRepository<Courier, Long> {

    String VIEW = "SELECT new com.reloop.orders.dto.CourierResponse(c.id, c.displayName, c.phone, c.zones, c.capacity, c.active, c.available, "
            + "(SELECT CAST(COUNT(s) AS integer) FROM Shipment s WHERE s.courier = c AND s.status IN ('ASSIGNED','PICKED_UP','IN_DELIVERY','FAILED_ATTEMPT')), "
            + "CASE WHEN c.identitySubject IS NOT NULL THEN true ELSE false END, c.version, c.updatedAt) FROM Courier c";

    /** Livreur avec sa charge actuelle, relu en base à chaque appel (la charge est calculée dans la même requête : pas de requête par livreur). */
    @Query(VIEW + " WHERE c.id = :id")
    Optional<CourierResponse> findResponse(@Param("id") long id);

    @Query(VIEW + " ORDER BY c.displayName, c.id")
    List<CourierResponse> findAllResponses();

    Optional<Courier> findByIdentityIssuerAndIdentitySubject(String issuer, String subject);

    /** Verrouille la ligne du livreur (SELECT … FOR NO KEY UPDATE) : sérialise les affectations concurrentes qui se disputent sa capacité. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("SELECT c FROM Courier c WHERE c.id = :id")
    Optional<Courier> lockById(@Param("id") long id);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Courier c SET c.available = :available, c.version = c.version + 1 WHERE c.id = :id AND c.active = true")
    int setAvailability(@Param("id") long id, @Param("available") boolean available);

    /** Désactiver un livreur le rend aussi indisponible (`available AND active`) ; `updated_at` est tenu par le déclencheur de la base. */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Courier c SET c.active = :active, c.available = CASE WHEN :active = true THEN c.available ELSE false END, c.version = c.version + 1 WHERE c.id = :id")
    int setActive(@Param("id") long id, @Param("active") boolean active);
}
