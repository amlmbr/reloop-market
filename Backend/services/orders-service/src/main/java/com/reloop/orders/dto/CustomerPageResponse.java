package com.reloop.orders.dto;

import java.util.List;

/** Page de clients commerciaux. */
public record CustomerPageResponse(List<CustomerResponse> items, long total, int page, int pageSize) {}
