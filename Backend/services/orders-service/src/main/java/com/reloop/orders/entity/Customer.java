package com.reloop.orders.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Generated;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.generator.EventType;
import org.hibernate.type.SqlTypes;

/**
 * Client COMMERCIAL (entreprise de réparation), distinct d'un compte de connexion Keycloak : le lien optionnel est la paire (auth_issuer, auth_subject) du jeton,
 * associée côté serveur. Jamais l'e-mail. Créé une fois, jamais modifié par l'application (pas de setter) ; `updated_at` est tenu par un déclencheur de la base.
 */
@Entity
@Table(name = "customers")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Customer {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "id")
    private Long id;

    @Column(name = "company_name", nullable = false, updatable = false)
    private String companyName;

    @Column(name = "contact_name")
    private String contactName;

    @Column(name = "email", nullable = false, updatable = false)
    private String email;

    @Column(name = "phone")
    private String phone;

    @Column(name = "address_line1")
    private String addressLine1;

    @Column(name = "postal_code")
    private String postalCode;

    @Column(name = "city")
    private String city;

    @JdbcTypeCode(SqlTypes.CHAR)
    @Column(name = "country_code", nullable = false, length = 2, columnDefinition = "char(2)")
    private String countryCode;

    @Column(name = "auth_issuer", updatable = false)
    private String authIssuer;

    @Column(name = "auth_subject", updatable = false)
    private String authSubject;

    /** PROFESSIONAL (fiches créées par le service commercial) ou INDIVIDUAL (inscription) ; jamais modifié par l'application. */
    @Column(name = "customer_type", nullable = false, updatable = false)
    private String customerType = "PROFESSIONAL";

    @Generated(event = EventType.INSERT)
    @Column(name = "created_at", insertable = false, updatable = false)
    private OffsetDateTime createdAt;

    public Customer(String companyName, String contactName, String email, String phone, String addressLine1, String postalCode, String city, String countryCode) {
        this.companyName = companyName;
        this.contactName = contactName;
        this.email = email;
        this.phone = phone;
        this.addressLine1 = addressLine1;
        this.postalCode = postalCode;
        this.city = city;
        this.countryCode = countryCode;
    }

    /** Fiche créée par le client lui-même (inscription) : particulier, rattaché à SON jeton. */
    public static Customer selfRegistered(String name, String email, String issuer, String subject) {
        Customer c = new Customer(name, null, email, null, null, null, null, "FR");
        c.customerType = "INDIVIDUAL";
        c.authIssuer = issuer;
        c.authSubject = subject;
        return c;
    }

    /** Coordonnées : la seule partie que le client modifie lui-même. */
    public void updateContact(String contactName, String phone, String addressLine1, String postalCode, String city, String countryCode) {
        this.contactName = contactName;
        this.phone = phone;
        this.addressLine1 = addressLine1;
        this.postalCode = postalCode;
        this.city = city;
        this.countryCode = countryCode;
    }

    /** Vrai si un compte de connexion est rapproché de ce client. */
    public boolean isLinked() {
        return authSubject != null;
    }
}
