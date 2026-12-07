package com.reloop.orders.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;

/** Création d'un client commercial (entreprise de réparation). */
public record CreateCustomerRequest(@NotBlank String companyName, String contactName, @NotBlank @Email String email, String phone,
                                String addressLine1, String postalCode, String city, String countryCode) {}
