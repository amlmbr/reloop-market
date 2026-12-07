package com.reloop.stock.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.util.UUID;

/** Installation d'un exemplaire réservé sur un équipement. */
public record UnitInstallRequest(@NotNull UUID repairId, @NotBlank @Size(max = 200) String installedOn) {}
