package com.reloop.orders.mapper;

import java.util.List;

import com.reloop.orders.dto.OrderDetailResponse;
import com.reloop.orders.dto.OrderHistoryResponse;
import com.reloop.orders.dto.OrderLineResponse;
import com.reloop.orders.dto.OrderResponse;
import com.reloop.orders.dto.SagaResponse;

/** Commande + lignes + historique + saga -> fiche détaillée. */
public final class OrderMapper {
    private OrderMapper() {}

    public static OrderDetailResponse toDetail(OrderResponse o, List<OrderLineResponse> items, List<OrderHistoryResponse> history, SagaResponse saga) {
        return new OrderDetailResponse(o.id(), o.customerId(), o.status(), o.totalCents(), o.currency(), o.createdAt(), o.updatedAt(), items, history, saga);
    }
}
