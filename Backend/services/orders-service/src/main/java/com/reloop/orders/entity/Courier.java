package com.reloop.orders.entity;

import java.time.OffsetDateTime;
import java.util.List;

/** Ligne de la table couriers (profil métier du livreur). */
public record Courier(long id, String identityIssuer, String identitySubject, String displayName, String phone, List<String> zones, int capacity, boolean active,
                      boolean available, long version, OffsetDateTime updatedAt) {}
