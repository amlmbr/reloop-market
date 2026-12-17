package com.reloop.orders.dto;

import java.time.OffsetDateTime;

/** `language` et `updatedAt` nuls : aucune préférence enregistrée pour ce compte. */
public record PreferencesResponse(String language, String theme, OffsetDateTime updatedAt) {}
