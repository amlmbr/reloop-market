package com.reloop.orders.dto;

/** Offre active. */
public record OfferResponse(int triggerProductId, int offeredProductId, int discountPercent, String modelVersion) {}
