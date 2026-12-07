package com.reloop.orders.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.Size;
import java.util.List;

/** Création d'une commande : lignes seulement, le serveur lit les prix et calcule le total. */
public record CreateOrderRequest(Long customerId, @NotEmpty @Size(max = 50) @Valid List<OrderLineRequest> items) {}
