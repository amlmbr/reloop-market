package com.reloop.orders.dto;

import java.util.List;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** Création d'un profil livreur (administration). `identitySubject` rapproche le profil de l'identité Keycloak du livreur ; il est unique. */
public record CreateCourierRequest(@NotBlank @Size(max = 120) String displayName, @Size(max = 40) String phone,
                                   @NotNull @Size(min = 1, max = 20) List<@Pattern(regexp = "[0-9]{2}|2[AB]") String> zones,
                                   @Min(1) @Max(50) Integer capacity, @Size(max = 200) String identitySubject) {}
