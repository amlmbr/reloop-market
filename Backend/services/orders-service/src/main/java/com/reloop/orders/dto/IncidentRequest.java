package com.reloop.orders.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** Incident signalé par le livreur : une tentative échoue (client absent, adresse, colis abîmé, refus) ; « OTHER » exige une note. */
public record IncidentRequest(@NotNull @Pattern(regexp = "CUSTOMER_ABSENT|ADDRESS_ISSUE|DAMAGED_PARCEL|REFUSED|OTHER") String kind, @Size(max = 500) String note) {}
