package com.reloop.orders.service;

/**
 * Saga de commande PERSISTANTE. Ce n'est PAS une transaction ACID globale : chaque étape est locale et idempotente (clés d'idempotence déterministes), chaque transition est
 * enregistrée avant l'étape suivante, et le réconciliateur reprend la saga depuis son état courant après un crash. @Transactional ne couvre que les petites transactions
 * locales d'une étape ; la cohérence entre stock, paiement et commande vient de la saga et de ses compensations.
 */
public interface OrderSagaService {

    /** Fait avancer la saga jusqu'à un état terminal ou bloqué (attente d'une reprise planifiée). Idempotent. */
    void advance(long orderId);

    /** Vrai si la saga est terminée ou si son bail de reprise est échu (exécutant disparu) : une requête répétée peut alors la reprendre. */
    boolean abandoned(long orderId);

    /** Ouvre l'annulation d'une commande payée (dans la transaction de l'appelant) ; faux si la saga n'est pas terminée normalement. */
    boolean beginCancellation(long orderId);
}
