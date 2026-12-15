package com.reloop.orders.mapper;

import java.util.List;
import java.util.Map;

import com.reloop.orders.dto.OrderDetailResponse;
import com.reloop.orders.dto.OrderHistoryResponse;
import com.reloop.orders.dto.OrderLineResponse;
import com.reloop.orders.dto.OrderResponse;
import com.reloop.orders.dto.SagaResponse;
import com.reloop.orders.dto.ShipmentResponse;
import com.reloop.orders.entity.Order;

/** Commande (entité ou projections) -> objets d'API. */
public final class OrderMapper {
    private OrderMapper() {}

    /** `tickets` : numéro de ticket par identifiant de commande (lu en une requête pour toute la page). */
    public static OrderResponse toResponse(Order o, Map<Long, String> tickets) {
        return new OrderResponse(o.getId(), o.getCustomer().getId(), o.getStatus(), o.getTotalCents(), o.getCurrency(), o.getCreatedAt(), o.getUpdatedAt(), tickets.get(o.getId()));
    }

    public static OrderDetailResponse toDetail(OrderResponse o, List<OrderLineResponse> items, List<OrderHistoryResponse> history, SagaResponse saga,
                                          ShipmentResponse shipment) {
        return new OrderDetailResponse(o.id(), o.customerId(), o.status(), o.totalCents(), o.currency(), o.createdAt(), o.updatedAt(), items, history, saga, shipment);
    }
}
