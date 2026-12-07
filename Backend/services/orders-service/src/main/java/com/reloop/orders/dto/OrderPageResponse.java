package com.reloop.orders.dto;

import java.util.List;

/** Page de commandes. */
public record OrderPageResponse(List<OrderResponse> items, long total, int page, int pageSize) {}
