package com.reloop.orders.dto;

import java.time.OffsetDateTime;
import java.util.List;

/** Livreur : profil métier, disponibilité déclarée et charge actuelle (missions actives). Aucune donnée d'identité Keycloak n'est renvoyée. */
public record CourierResponse(long id, String displayName, String phone, List<String> zones, int capacity, boolean active, boolean available, int load,
                              boolean identityLinked, long version, OffsetDateTime updatedAt) {}
