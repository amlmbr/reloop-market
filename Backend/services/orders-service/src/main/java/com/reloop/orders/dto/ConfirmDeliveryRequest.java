package com.reloop.orders.dto;

import java.util.List;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/** Confirmation de livraison : personne qui a reçu et note ; `lines` facultatif (par défaut tout ce qui est dû). Une quantité supérieure à celle commandée est refusée. */
public record ConfirmDeliveryRequest(@Size(max = 120) String receivedBy, @Size(max = 300) String note, @Valid List<Line> lines) {
    public record Line(@NotNull Long orderItemId, @NotNull @Min(0) Integer deliveredQuantity) {}
}
