package com.reloop.stock.service;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/** Tâche planifiée : libère périodiquement le stock des réservations échues (voir InventoryService.expireDue). */
@Component
public class ReservationSweeper {
    private final InventoryService service;

    public ReservationSweeper(InventoryService service) { this.service = service; }

    @Scheduled(fixedDelayString = "${reloop.reservation.sweep-delay-ms:15000}")
    void sweepExpired() { service.expireDue(); }
}
