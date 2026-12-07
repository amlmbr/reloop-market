package com.reloop.stock.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import java.util.UUID;

/** Réservation d'un exemplaire certifié pour un dossier de réparation. */
public record UnitReserveRequest(@NotNull UUID repairId, @Min(1) @Max(4320) Integer ttlMinutes) {}
