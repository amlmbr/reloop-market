package com.reloop.stock.mapper;

import java.util.List;
import java.util.UUID;

import com.reloop.stock.dto.ReservationItemResponse;
import com.reloop.stock.dto.ReservationResponse;
import com.reloop.stock.repository.ReservationHead;

/** En-tête de réservation + lignes -> objet d'API. */
public final class ReservationMapper {
    private ReservationMapper() {}

    public static ReservationResponse toResponse(UUID id, ReservationHead head, List<ReservationItemResponse> items) {
        return new ReservationResponse(id, head.getOrderId(), head.getRepairId(), head.getStatus(), head.getExpiresAt(), items);
    }
}
