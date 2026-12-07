package com.reloop.orders.repository;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import com.reloop.orders.dto.CustomerPageResponse;
import com.reloop.orders.dto.CustomerResponse;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Accès SQL à la table customers (clients COMMERCIAUX, distincts des comptes de connexion Keycloak). */
@Repository
public class CustomerRepository {
    private static final String COLS = "id, company_name, contact_name, email, phone, address_line1, postal_code, city, country_code, auth_subject IS NOT NULL, created_at";

    private final JdbcClient jdbc;

    public CustomerRepository(JdbcClient jdbc) { this.jdbc = jdbc; }

    private static CustomerResponse row(java.sql.ResultSet rs, int n) throws java.sql.SQLException {
        return new CustomerResponse(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getString(4), rs.getString(5), rs.getString(6),
                rs.getString(7), rs.getString(8), rs.getString(9), rs.getBoolean(10), rs.getObject(11, OffsetDateTime.class));
    }

    public CustomerPageResponse page(String q, int page, int pageSize) {
        String where = q == null || q.isBlank() ? "" : " WHERE company_name ILIKE ? OR email ILIKE ?";
        List<Object> p = new ArrayList<>();
        if (!where.isEmpty()) { p.add("%" + q.trim() + "%"); p.add("%" + q.trim() + "%"); }
        long total = jdbc.sql("SELECT count(*) FROM customers" + where).params(p).query(Long.class).single();
        p.add(pageSize);
        p.add((long) (page - 1) * pageSize);
        List<CustomerResponse> items = jdbc.sql("SELECT " + COLS + " FROM customers" + where + " ORDER BY company_name, id LIMIT ? OFFSET ?").params(p).query(CustomerRepository::row).list();
        return new CustomerPageResponse(items, total, page, pageSize);
    }

    public Optional<CustomerResponse> find(long id) {
        return jdbc.sql("SELECT " + COLS + " FROM customers WHERE id = ?").param(id).query(CustomerRepository::row).optional();
    }

    /** Une violation d'unicité (email) remonte en DuplicateKeyException. */
    public CustomerResponse insert(String companyName, String contactName, String email, String phone, String addressLine1, String postalCode,
                                   String city, String countryCode) {
        return jdbc.sql("INSERT INTO customers (company_name, contact_name, email, phone, address_line1, postal_code, city, country_code) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING " + COLS)
                .params(companyName, contactName, email, phone, addressLine1, postalCode, city, countryCode)
                .query(CustomerRepository::row).single();
    }
}
