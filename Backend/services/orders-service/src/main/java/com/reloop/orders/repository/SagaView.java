package com.reloop.orders.repository;

import java.util.UUID;

/** Lecture d'une saga jointe à sa commande (client, montant) : projection relue en base à chaque appel ; `version` est celle que lira le compare-and-set. */
public interface SagaView {
    UUID getId();
    long getOrderId();
    String getState();
    String getStepsCompleted();
    UUID getReservationId();
    UUID getPaymentId();
    String getLastError();
    String getNextAction();
    int getAttemptCount();
    long getCustomerId();
    long getTotalCents();
    String getCurrency();
    long getVersion();
}
