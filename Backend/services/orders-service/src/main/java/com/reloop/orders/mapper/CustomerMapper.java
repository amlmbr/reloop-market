package com.reloop.orders.mapper;

import com.reloop.orders.dto.CustomerResponse;
import com.reloop.orders.entity.Customer;

/** Client commercial (entité) -> objet d'API. */
public final class CustomerMapper {
    private CustomerMapper() {}

    public static CustomerResponse toResponse(Customer c) {
        return new CustomerResponse(c.getId(), c.getCompanyName(), c.getContactName(), c.getEmail(), c.getPhone(), c.getAddressLine1(), c.getPostalCode(), c.getCity(),
                c.getCountryCode(), c.isLinked(), c.getCreatedAt(), c.getCustomerType());
    }
}
