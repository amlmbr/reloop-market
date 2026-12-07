package com.reloop.stock.dto;

import java.time.OffsetDateTime;
import java.util.Map;

/** Contrôle qualité enregistré (historique append-only de l'exemplaire). */
public record QualityCheckResponse(long id, String checkType, String result, String grade, Map<String, Object> measurements, String notes,
                               String inspector, OffsetDateTime checkedAt) {}
