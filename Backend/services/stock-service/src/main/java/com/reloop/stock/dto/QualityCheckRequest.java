package com.reloop.stock.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.util.Map;

/** Contrôle qualité d'un exemplaire (type, résultat PASS/FAIL, grade, mesures, notes). */
public record QualityCheckRequest(@NotBlank String checkType, @NotBlank String result, String grade, Map<String, Object> measurements,
                                    @Size(max = 1000) String notes) {}
