package com.reloop.orders.service;

import com.reloop.orders.repository.SagaRepository;
import org.springframework.data.domain.PageRequest;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/**
 * Réconciliateur : reprend les sagas dont une action est planifiée et échue (résultat de paiement inconnu, compensation à
 * rejouer, étape bloquée, ou saga abandonnée par un crash : chaque saga porte une reprise de sécurité à +60 s).
 * Un bail (next_action_at repoussé de 30 s) évite que deux instances traitent la même saga ; les appels sortants étant
 * idempotents, un double passage reste sans effet.
 */
@Component
public class SagaReconciler {
    private static final Logger log = LoggerFactory.getLogger(SagaReconciler.class);
    private final SagaRepository sagas;
    private final OrderSagaService saga;

    public SagaReconciler(SagaRepository sagas, OrderSagaService saga) {
        this.sagas = sagas;
        this.saga = saga;
    }

    @Scheduled(fixedDelayString = "${reloop.saga.reconcile-delay-ms:3000}")
    public void reconcile() {
        for (long orderId : sagas.findDueOrderIds(PageRequest.of(0, 10))) {
            if (sagas.lease(orderId) != 1) continue;
            try {
                saga.advance(orderId);
            } catch (RuntimeException e) {
                log.error("reprise de la saga de la commande {} en échec : {}", orderId, e.toString());
            }
        }
    }
}
