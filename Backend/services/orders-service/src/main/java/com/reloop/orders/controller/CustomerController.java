package com.reloop.orders.controller;

import com.reloop.common.dto.Linked;
import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.CreateCustomerRequest;
import com.reloop.orders.dto.CustomerPageResponse;
import com.reloop.orders.dto.CustomerResponse;
import com.reloop.orders.service.CustomerService;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

/** API REST /v1/customers : clients commerciaux (entreprises de réparation). */
@RestController
@RequestMapping("/v1/customers")
public class CustomerController {
    private final CustomerService customers;

    public CustomerController(CustomerService customers) { this.customers = customers; }

    @GetMapping
    @PreAuthorize("hasAnyRole('admin','sales','analyst')")
    public CustomerPageResponse customers(@RequestParam(required = false) String q, @RequestParam(defaultValue = "1") int page,
                                          @RequestParam(name = "page_size", defaultValue = "20") int pageSize) {
        if (page < 1 || pageSize < 1 || pageSize > 100) throw new ApiException(422, "VALIDATION_ERROR", "page ≥ 1 et 1 ≤ page_size ≤ 100");
        return customers.list(q, page, pageSize);
    }

    @GetMapping("/{id}")
    @PreAuthorize("hasAnyRole('admin','sales','analyst')")
    public CustomerResponse customer(@PathVariable long id) { return customers.get(id); }

    @PostMapping
    @PreAuthorize("hasAnyRole('admin','sales')")
    public ResponseEntity<CustomerResponse> createCustomer(@Valid @RequestBody CreateCustomerRequest in) {
        return Linked.created(customers.create(in));
    }
}
