package com.reloop.orders.dto;

import jakarta.validation.constraints.Size;

/** Corps générique d'une action de livraison : motif ou note libre (obligatoire selon l'action, contrôlé par le service). */
public record DeliveryReasonRequest(@Size(max = 300) String reason) {}
