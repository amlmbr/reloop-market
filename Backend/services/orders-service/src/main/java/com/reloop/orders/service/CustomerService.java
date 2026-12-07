package com.reloop.orders.service;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.CreateCustomerRequest;
import com.reloop.orders.dto.CustomerPageResponse;
import com.reloop.orders.dto.CustomerResponse;
import com.reloop.orders.repository.CustomerRepository;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;

/** Clients COMMERCIAUX (entreprises de réparation). Distincts des comptes de connexion Keycloak (lien optionnel par iss+sub). */
@Service
public class CustomerService {
    private final CustomerRepository repo;

    public CustomerService(CustomerRepository repo) { this.repo = repo; }

    public CustomerPageResponse list(String q, int page, int pageSize) {
        return repo.page(q, page, pageSize);
    }

    public CustomerResponse get(long id) {
        return repo.find(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "client introuvable"));
    }

    public CustomerResponse create(CreateCustomerRequest in) {
        String country = in.countryCode() == null ? "FR" : in.countryCode().trim().toUpperCase();
        if (country.length() != 2) throw new ApiException(422, "VALIDATION_ERROR", "country_code : 2 lettres");
        try {
            return repo.insert(in.companyName().trim(), in.contactName(), in.email().trim().toLowerCase(), in.phone(), in.addressLine1(), in.postalCode(), in.city(), country);
        } catch (DuplicateKeyException e) {
            throw new ApiException(409, "CUSTOMER_EXISTS", "un client avec cet email existe déjà");
        }
    }
}
