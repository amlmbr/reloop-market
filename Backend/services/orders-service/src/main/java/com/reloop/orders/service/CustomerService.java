package com.reloop.orders.service;

import com.reloop.orders.dto.CreateCustomerRequest;
import com.reloop.orders.dto.CustomerPageResponse;
import com.reloop.orders.dto.CustomerResponse;

/** Clients COMMERCIAUX (entreprises de réparation). Distincts des comptes de connexion Keycloak (lien optionnel par iss+sub). */
public interface CustomerService {

    CustomerPageResponse list(String q, int page, int pageSize);

    CustomerResponse get(long id);

    /** Crée un client ; 409 si l'e-mail existe déjà. */
    CustomerResponse create(CreateCustomerRequest in);
}
