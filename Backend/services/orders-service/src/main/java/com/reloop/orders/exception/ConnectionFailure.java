package com.reloop.orders.exception;

/** Échec de COMMUNICATION (connexion coupée ou refusée avant toute réponse), distinct d'un délai dépassé : seul celui-là peut être rejoué sans risque quand la demande porte une Idempotency-Key. */
public class ConnectionFailure extends TransientFailure {
    public ConnectionFailure(String message) { super(message); }
}
