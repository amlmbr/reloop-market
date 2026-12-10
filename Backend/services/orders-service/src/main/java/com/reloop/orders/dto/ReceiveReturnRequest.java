package com.reloop.orders.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** Réception d'un colis retourné et contrôle : OK ou DAMAGED. Aucune remise en stock automatique (voir ADR-031). */
public record ReceiveReturnRequest(@NotNull @Pattern(regexp = "OK|DAMAGED") String qc, @Size(max = 300) String note) {}
