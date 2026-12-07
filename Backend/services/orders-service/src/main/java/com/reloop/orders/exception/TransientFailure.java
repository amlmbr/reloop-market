package com.reloop.orders.exception;

/** Échec technique d'un appel sortant (réseau, timeout, 5xx, circuit ouvert, bulkhead plein) : le résultat côté distant est INCONNU, jamais un refus métier. */
public class TransientFailure extends RuntimeException {
    public TransientFailure(String message) { super(message); }
}
