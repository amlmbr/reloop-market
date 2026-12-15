package com.reloop.orders.service;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.CreateCustomerRequest;
import com.reloop.orders.dto.CustomerPageResponse;
import com.reloop.orders.dto.CustomerResponse;
import com.reloop.orders.entity.Customer;
import com.reloop.orders.mapper.CustomerMapper;
import com.reloop.orders.repository.CustomerRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Clients commerciaux : lecture paginée (Specification), création avec unicité de l'e-mail contrôlée par la base. Transactions courtes, locales. */
@Service
@RequiredArgsConstructor
public class CustomerServiceImpl implements CustomerService {
    private final CustomerRepository customers;

    @Override
    @Transactional(readOnly = true)
    public CustomerPageResponse list(String q, int page, int pageSize) {
        String like = q == null || q.isBlank() ? null : "%" + q.trim().toLowerCase() + "%";
        Specification<Customer> spec = Specification.<Customer>unrestricted()
                .and((r, query, cb) -> like == null ? null : cb.or(cb.like(cb.lower(r.get("companyName")), like), cb.like(cb.lower(r.get("email")), like)));
        Page<Customer> result = customers.findAll(spec, PageRequest.of(page - 1, pageSize, Sort.by("companyName", "id")));
        return new CustomerPageResponse(result.map(CustomerMapper::toResponse).getContent(), result.getTotalElements(), page, pageSize);
    }

    @Override
    @Transactional(readOnly = true)
    public CustomerResponse get(long id) {
        return customers.findById(id).map(CustomerMapper::toResponse).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "client introuvable"));
    }

    @Override
    @Transactional
    public CustomerResponse create(CreateCustomerRequest in) {
        String country = in.countryCode() == null ? "FR" : in.countryCode().trim().toUpperCase();
        if (country.length() != 2) throw new ApiException(422, "VALIDATION_ERROR", "country_code : 2 lettres");
        Customer customer = new Customer(in.companyName().trim(), in.contactName(), in.email().trim().toLowerCase(), in.phone(), in.addressLine1(), in.postalCode(), in.city(), country);
        try {
            customers.saveAndFlush(customer);   // l'INSERT part ici : la violation d'unicité de l'e-mail doit se produire dans ce bloc
        } catch (DataIntegrityViolationException e) {
            throw new ApiException(409, "CUSTOMER_EXISTS", "un client avec cet email existe déjà");
        }
        return CustomerMapper.toResponse(customer);
    }
}
