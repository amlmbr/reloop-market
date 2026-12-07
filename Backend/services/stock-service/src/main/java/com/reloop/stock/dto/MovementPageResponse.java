package com.reloop.stock.dto;

import java.util.List;

/** Page du journal des mouvements de stock. */
public record MovementPageResponse(List<MovementResponse> items, long total, int page, int pageSize) {}
