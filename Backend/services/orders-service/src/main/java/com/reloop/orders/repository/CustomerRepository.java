package com.reloop.orders.repository;

import java.util.Optional;

import com.reloop.orders.entity.Customer;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Clients COMMERCIAUX (table customers), distincts des comptes de connexion Keycloak. */
public interface CustomerRepository extends JpaRepository<Customer, Long>, JpaSpecificationExecutor<Customer> {

    /** Un client connecté n'est QUE le client commercial lié à (iss, sub) de son jeton : jamais un identifiant fourni par le frontend. */
    @Query("SELECT c.id FROM Customer c WHERE c.authIssuer = :issuer AND c.authSubject = :subject")
    Optional<Long> findLinkedCustomerId(@Param("issuer") String issuer, @Param("subject") String subject);

    Optional<Customer> findByAuthIssuerAndAuthSubject(String authIssuer, String authSubject);
}
