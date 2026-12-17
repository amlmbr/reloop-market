package com.reloop.orders.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * Informations que le client peut saisir lui-même. `name` et `email` ne servent qu'à CRÉER sa fiche ; ensuite le nom (ou l'entreprise), l'e-mail, le type de client, le rôle et le
 * rattachement à une entreprise ne sont pas modifiables ici.
 */
public record MyProfileRequest(@Size(max = 120) String name, @Email @Size(max = 200) String email, @Size(max = 120) String contactName, @Size(max = 40) String phone,
                               @Size(max = 200) String addressLine1, @Size(max = 20) String postalCode, @Size(max = 100) String city,
                               @Pattern(regexp = "[A-Za-z]{2}") String countryCode) {}
