package com.reloop.orders.dto;

import java.util.LinkedHashMap;
import java.util.Map;
import com.reloop.common.dto.Link;
import com.reloop.common.dto.Linked;

import java.time.OffsetDateTime;

/** Client commercial (entreprise de réparation). */
public record CustomerResponse(long id, String companyName, String contactName, String email, String phone, String addressLine1,
                           String postalCode, String city, String countryCode, boolean linkedAccount, OffsetDateTime createdAt,
                           String customerType) implements Linked {
    @Override
    public Map<String, Link> links() {
        Map<String, Link> links = new LinkedHashMap<>();
        links.put("self", Link.get("/v1/customers/" + id));
        links.put("collection", Link.get("/v1/customers"));
        return links;
    }
}
