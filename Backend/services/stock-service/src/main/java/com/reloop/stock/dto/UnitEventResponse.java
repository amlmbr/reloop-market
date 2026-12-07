package com.reloop.stock.dto;

import java.time.OffsetDateTime;
import java.util.Map;

/** Évènement de l'historique d'un exemplaire (append-only). */
public record UnitEventResponse(long id, String eventType, String fromStatus, String toStatus, String actor, Map<String, Object> detail, OffsetDateTime occurredAt) {}
