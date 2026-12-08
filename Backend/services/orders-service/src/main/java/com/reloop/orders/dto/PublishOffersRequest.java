package com.reloop.orders.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.util.List;

/** Remplace l'ensemble des offres publiées (liste vide : plus aucune remise). */
public record PublishOffersRequest(@NotBlank @Size(max = 100) String modelVersion, @NotNull @Size(max = 1000) @Valid List<OfferRequest> items) {}
