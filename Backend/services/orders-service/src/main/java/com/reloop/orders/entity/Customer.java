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

    @Column(name = "contact_name", updatable = false)
    private String contactName;

    @Column(name = "email", nullable = false, updatable = false)
    private String email;

    @Column(name = "phone", updatable = false)
    private String phone;

    @Column(name = "address_line1", updatable = false)
    private String addressLine1;

    @Column(name = "postal_code", updatable = false)
    private String postalCode;

    @Column(name = "city", updatable = false)
    private String city;

    @JdbcTypeCode(SqlTypes.CHAR)
    @Column(name = "country_code", nullable = false, updatable = false, length = 2, columnDefinition = "char(2)")
    private String countryCode;

    @Column(name = "auth_issuer", updatable = false)
    private String authIssuer;

    @Column(name = "auth_subject", updatable = false)
    private String authSubject;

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

    /** Vrai si un compte de connexion est rapproché de ce client. */
    public boolean isLinked() {
        return authSubject != null;
    }
}
