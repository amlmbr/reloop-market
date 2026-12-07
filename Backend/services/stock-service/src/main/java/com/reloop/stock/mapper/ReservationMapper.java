package com.reloop.stock.mapper;

import java.util.List;
import java.util.UUID;

import com.reloop.stock.dto.ReservationItemResponse;
import com.reloop.stock.dto.ReservationResponse;
import com.reloop.stock.entity.ReservationHead;

/** En-tête de réservation (entité) + lignes -> objet d'API. */
public final class ReservationMapper {
    private ReservationMapper() {}

    public static ReservationResponse toResponse(UUID id, ReservationHead head, List<ReservationItemResponse> items) {
        return new ReservationResponse(id, head.orderId(), head.repairId(), head.status(), head.expiresAt(), items);
    }
}
