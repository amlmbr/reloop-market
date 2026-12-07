package com.reloop.stock.dto;

import java.util.List;

/** Page de lignes de stock. */
public record StockPageResponse(List<StockLineResponse> items, long total, int page, int pageSize) {}
