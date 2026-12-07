package com.reloop.stock.dto;

import java.util.List;

/** Page d'exemplaires. */
public record UnitPageResponse(List<UnitResponse> items, long total, int page, int pageSize) {}
