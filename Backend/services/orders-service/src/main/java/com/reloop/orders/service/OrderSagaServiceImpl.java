package com.reloop.orders.service;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.LinkedHashMap;
import java.util.UUID;
import java.util.concurrent.ThreadLocalRandom;

import com.reloop.common.config.CorrelationFilter;
import com.reloop.common.event.OutboxWriter;
import com.reloop.orders.client.DownstreamResponse;
import com.reloop.orders.client.InventoryClient;
import com.reloop.orders.client.PaymentClient;
import com.reloop.orders.exception.TransientFailure;
import com.reloop.orders.entity.OrderStatusHistory;
import com.reloop.orders.mapper.SagaMapper;
import com.reloop.orders.repository.CustomerEmailRepository;
import com.reloop.orders.repository.OrderRepository;
import com.reloop.orders.repository.OrderStatusHistoryRepository;
import com.reloop.orders.repository.SagaRepository;
import com.reloop.orders.repository.ShipmentEventRepository;
import com.reloop.orders.repository.ShipmentRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.slf4j.MDC;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Saga de commande PERSISTANTE (table saga_instances). Ce n'est PAS une transaction ACID globale : chaque étape est locale
 * et idempotente (clés d'idempotence déterministes « order-{id}-reserve-1 », « order-{id}-pay-1 »), et chaque transition est
 * enregistrée avant l'étape suivante. Après un crash, le réconciliateur reprend la saga depuis son état courant.
 *
 *   STARTED -> STOCK_RESERVING -> STOCK_RESERVED -> PAYMENT_PENDING -> COMPLETED            (commande PAID)
 *                    |                                  |  ^
 *                    | stock refusé                     |  | résultat inconnu (timeout) : PAYMENT_UNKNOWN, JAMAIS un refus
 *                    v                                  v  |
 *                  FAILED (CANCELLED)              COMPENSATING -> COMPENSATED (PAYMENT_FAILED / CANCELLED)
 *                                                   COMPENSATION_FAILED : échec visible et rejouable
 *
 * Annulation d'une commande PAYÉE, avant la prise en charge par le livreur (COMPLETED -> CANCELLING -> CANCELLED) :
 *   remboursement du paiement simulé (clé « order-{id}-refund-1 »), puis libération du stock réservé, puis statut CANCELLED.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class OrderSagaServiceImpl implements OrderSagaService {
    private static final int MAX_STEPS_PER_RUN = 12;

    private enum Outcome { CONTINUE, BLOCKED, TERMINAL }

    /** Un autre exécutant (requête répétée, réconciliateur) a fait avancer la saga : celui-ci s'arrête sans rien modifier. */
    private static class StaleSagaException extends RuntimeException {
        StaleSagaException() { super("saga modifiée par un autre exécutant", null, false, false); }
    }

    private final SagaRepository sagas;
    private final OrderRepository orders;
    private final OrderStatusHistoryRepository history;
    private final ShipmentRepository shipments;
    private final ShipmentEventRepository shipmentEvents;
    private final TransactionTemplate tx;
    private final InventoryClient inventory;
    private final PaymentClient payment;
    private final OutboxWriter outbox;
    private final CustomerEmailRepository customerEmails;
    private final SagaMapper sagaMapper;

    @Override
    public void advance(long orderId) {
        for (int i = 0; i < MAX_STEPS_PER_RUN; i++) {
            SagaState s = sagaMapper.toState(sagas.findView(orderId).orElseThrow());
            Outcome o;
            try {
                o = switch (s.state()) {
                    case "STARTED" -> toReserving(s);
                    case "STOCK_RESERVING" -> reserve(s);
                    case "STOCK_RESERVED" -> toPaymentPending(s);
                    case "PAYMENT_PENDING" -> pay(s);
                    case "PAYMENT_UNKNOWN" -> reconcile(s);
                    case "COMPENSATING", "COMPENSATION_FAILED" -> compensate(s);
                    case "CANCELLING" -> cancelling(s);
                    default -> Outcome.TERMINAL;
                };
            } catch (StaleSagaException e) {
                log.debug("commande {} : saga déjà reprise par un autre exécutant", orderId);
                return;
            }
            if (o != Outcome.CONTINUE) return;
        }
    }

    @Override
    public boolean abandoned(long orderId) {
        return sagas.isAbandoned(orderId).orElseThrow();
    }

    // ---- étapes ---------------------------------------------------------------------------------------------
    private Outcome toReserving(SagaState s) {
        persist(s, "STOCK_RESERVING", s.steps(), s.reservationId(), s.paymentId(), null, 0, "ADVANCE", 60);
        return Outcome.CONTINUE;
    }

    private Outcome reserve(SagaState s) {
        List<Map<String, Object>> items = orders.reservationLines(s.orderId()).stream()
                .map(l -> Map.<String, Object>of("product_id", l.getProductId(), "quantity", l.getQuantity())).toList();
        DownstreamResponse r;
        try {
            r = inventory.reserve(s.orderId(), items, "order-" + s.orderId() + "-reserve-1", null);
        } catch (TransientFailure e) {
            return block(s, "RETRY_RESERVE", e.getMessage());
        }
        if (r.status() == 200 || r.status() == 201) {
            UUID rid = UUID.fromString(r.str("id"));
            tx.executeWithoutResult(st -> {
                persist(s, "STOCK_RESERVED", plus(s.steps(), "STOCK_RESERVED"), rid, s.paymentId(), null, 0, "ADVANCE", 60);
                ensureStatus(s.orderId(), "STOCK_RESERVED", "PENDING");
            });
            return Outcome.CONTINUE;
        }
        if (r.status() == 409 && "INSUFFICIENT_STOCK".equals(r.str("code"))) {
            tx.executeWithoutResult(st -> {
                persist(s, "FAILED", plus(s.steps(), "STOCK_RESERVE_REFUSED"), null, null, r.str("detail"), s.attempts(), null, 0);
                ensureStatus(s.orderId(), "CANCELLED", "PENDING");
            });
            return Outcome.TERMINAL;
        }
        return block(s, "RETRY_RESERVE", "inventory a répondu HTTP " + r.status() + " " + r.str("code"));
    }

    private Outcome toPaymentPending(SagaState s) {
        tx.executeWithoutResult(st -> {
            persist(s, "PAYMENT_PENDING", s.steps(), s.reservationId(), s.paymentId(), null, 0, "ADVANCE", 60);
            ensureStatus(s.orderId(), "PAYMENT_PENDING", "STOCK_RESERVED");
        });
        return Outcome.CONTINUE;
    }

    private Outcome pay(SagaState s) {
        if (s.steps().contains("PAYMENT_SUCCEEDED")) return confirm(s);
        String simulate = s.steps().stream().filter(x -> x.startsWith("SIMULATE:")).map(x -> x.substring(9)).findFirst().orElse(null);
        DownstreamResponse r;
        try {
            r = payment.pay(s.orderId(), s.totalCents(), s.currency(), "order-" + s.orderId() + "-pay-1", false, simulate, null);
        } catch (TransientFailure e) {
            return toUnknown(s, e.getMessage()); // timeout / réseau : résultat INCONNU, on réconcilie, on ne refuse pas
        }
        String status = r.str("status");
        if ((r.status() == 200 || r.status() == 201) && "SUCCEEDED".equals(status)) return paymentSucceeded(s, UUID.fromString(r.str("id")));
        if ((r.status() == 200 || r.status() == 201) && "DECLINED".equals(status)) return declined(s, UUID.fromString(r.str("id")));
        if (r.status() == 409 && "ALREADY_PAID".equals(r.str("code"))) return toUnknown(s, "paiement déjà enregistré : réconciliation");
        if (r.status() == 409 && "PAYMENT_ALREADY_DECLINED".equals(r.str("code"))) return toUnknown(s, "refus déjà enregistré : réconciliation");
        if ((r.status() == 200 || r.status() == 201) || (r.status() == 409 && "PAYMENT_IN_PROGRESS".equals(r.str("code")))) return toUnknown(s, "résultat du paiement non connu");
        return block(s, "RETRY_PAYMENT", "payment a répondu HTTP " + r.status() + " " + r.str("code"));
    }

    private Outcome paymentSucceeded(SagaState s, UUID paymentId) {
        SagaState next = new SagaState(s.id(), s.orderId(), "PAYMENT_PENDING", plus(s.steps(), "PAYMENT_SUCCEEDED"), s.reservationId(), paymentId, 0, s.customerId(), s.totalCents(), s.currency(), s.version() + 1);
        persist(s, "PAYMENT_PENDING", next.steps(), s.reservationId(), paymentId, null, 0, "ADVANCE", 60);
        return confirm(next);
    }

    private Outcome confirm(SagaState s) {
        DownstreamResponse r;
        try {
            r = inventory.confirm(s.reservationId());
        } catch (TransientFailure e) {
            return block(s, "RETRY_CONFIRM", e.getMessage());
        }
        if (r.status() == 200) {
            tx.executeWithoutResult(st -> {
                persist(s, "COMPLETED", plus(s.steps(), "RESERVATION_CONFIRMED"), s.reservationId(), s.paymentId(), null, 0, null, 0);
                ensureStatus(s.orderId(), "PAID", "PAYMENT_PENDING");
                issueTicket(s.orderId());      // le ticket de livraison naît avec le paiement
                customerEmails.enqueue(s.orderId(), "ORDER_CONFIRMED");
            });
            return Outcome.TERMINAL;
        }
        if (r.status() == 409) { // payé mais réservation perdue : intervention humaine (remboursement), visible, jamais silencieux
            persist(s, "COMPENSATION_FAILED", s.steps(), s.reservationId(), s.paymentId(),
                    "PAYE_MAIS_RESERVATION_PERDUE (" + r.str("code") + ") : remboursement manuel requis", s.attempts() + 1, null, 0);
            return Outcome.TERMINAL;
        }
        return block(s, "RETRY_CONFIRM", "inventory a répondu HTTP " + r.status());
    }

    private Outcome declined(SagaState s, UUID paymentId) {
        tx.executeWithoutResult(st -> {
            persist(s, "COMPENSATING", plus(s.steps(), "PAYMENT_DECLINED"), s.reservationId(), paymentId, null, 0, "ADVANCE", 60);
            ensureStatus(s.orderId(), "COMPENSATION_PENDING", "PAYMENT_PENDING");
        });
        return Outcome.CONTINUE;
    }

    private Outcome toUnknown(SagaState s, String why) {
        int attempts = s.attempts() + 1;
        persist(s, "PAYMENT_UNKNOWN", s.steps(), s.reservationId(), s.paymentId(), why, attempts, "RECONCILE_PAYMENT", Math.min(60, 3L * attempts));
        log.warn("commande {} : paiement INCONNU ({}), réconciliation planifiée", s.orderId(), why);
        return Outcome.BLOCKED;
    }

    private Outcome reconcile(SagaState s) {
        DownstreamResponse r;
        try {
            r = payment.paymentByOrder(s.orderId());
        } catch (TransientFailure e) {
            return toUnknown(s, e.getMessage());
        }
        if (r.status() == 404) { // aucun paiement n'existe côté payment-service : on peut le (re)demander avec la MÊME clé
            persist(s, "PAYMENT_PENDING", s.steps(), s.reservationId(), s.paymentId(), null, 0, "ADVANCE", 60);
            return Outcome.CONTINUE;
        }
        if (r.status() == 200) {
            String status = r.str("status");
            if ("SUCCEEDED".equals(status)) return paymentSucceeded(s, UUID.fromString(r.str("id")));
            if ("DECLINED".equals(status)) return declined(s, UUID.fromString(r.str("id")));
        }
        return toUnknown(s, "paiement toujours non résolu");
    }

    private Outcome compensate(SagaState s) {
        if (s.steps().contains("PAYMENT_SUCCEEDED")) return Outcome.TERMINAL; // payé : jamais de libération automatique, intervention humaine
        DownstreamResponse r;
        try {
            r = inventory.release(s.reservationId(), s.steps().contains("PAYMENT_DECLINED") ? "PAYMENT_DECLINED" : "ORDER_CANCELLED");
        } catch (TransientFailure e) {
            int attempts = s.attempts() + 1;
            // compensation en échec : état visible (COMPENSATION_FAILED après 8 essais) et rejouée sans fin avec backoff
            persist(s, attempts >= 8 ? "COMPENSATION_FAILED" : "COMPENSATING", s.steps(), s.reservationId(), s.paymentId(), e.getMessage(),
                    attempts, "RETRY_RELEASE", Math.min(300, 5L * attempts));
            return Outcome.BLOCKED;
        }
        if (r.status() == 200) {
            String target = s.steps().contains("PAYMENT_DECLINED") ? "PAYMENT_FAILED" : "CANCELLED";
            tx.executeWithoutResult(st -> {
                persist(s, "COMPENSATED", plus(s.steps(), "STOCK_RELEASED"), s.reservationId(), s.paymentId(), null, 0, null, 0);
                ensureStatus(s.orderId(), target, "COMPENSATION_PENDING");
            });
            return Outcome.TERMINAL;
        }
        return block(s, "RETRY_RELEASE", "inventory a répondu HTTP " + r.status() + " " + r.str("code"));
    }

    @Override
    public boolean beginCancellation(long orderId) {
        return sagas.startCancellation(orderId) == 1;
    }

    private Outcome cancelling(SagaState s) {
        if (s.paymentId() == null || s.reservationId() == null) { // commande ancienne sans paiement ou réservation connus : intervention humaine, visible
            persist(s, "COMPENSATION_FAILED", s.steps(), s.reservationId(), s.paymentId(), "ANNULATION_IMPOSSIBLE : paiement ou réservation introuvable", s.attempts() + 1, null, 0);
            return Outcome.TERMINAL;
        }
        if (!s.steps().contains("PAYMENT_REFUNDED")) {
            DownstreamResponse r;
            try {
                r = payment.refund(s.paymentId(), "order-" + s.orderId() + "-refund-1", "ORDER_CANCELLED");
            } catch (TransientFailure e) {
                return block(s, "RETRY_REFUND", e.getMessage());
            }
            if (r.status() == 200 || r.status() == 201) {
                persist(s, "CANCELLING", plus(s.steps(), "PAYMENT_REFUNDED"), s.reservationId(), s.paymentId(), null, 0, "ADVANCE", 30);
                return Outcome.CONTINUE;
            }
            return block(s, "RETRY_REFUND", "payment a répondu HTTP " + r.status() + " " + r.str("code"));
        }
        DownstreamResponse r;
        try {
            r = inventory.release(s.reservationId(), "ORDER_CANCELLED_BEFORE_PICKUP");
        } catch (TransientFailure e) {
            return block(s, "RETRY_RELEASE", e.getMessage());
        }
        if (r.status() == 200) {
            tx.executeWithoutResult(st -> {
                persist(s, "CANCELLED", plus(s.steps(), "STOCK_RELEASED"), s.reservationId(), s.paymentId(), null, 0, null, 0);
                ensureStatus(s.orderId(), "CANCELLED", "CANCELLING");
                if (shipments.completeCancel(s.orderId()) == 1) shipmentEvents.appendForOrder(s.orderId(), "CANCELLED", null, "CANCELLED", "system", "system", null, null);
                Map<String, Object> payload = new LinkedHashMap<>();
                payload.put("order_id", s.orderId());
                payload.put("customer_id", s.customerId());
                payload.put("total_cents", s.totalCents());
                payload.put("currency", s.currency());
                payload.put("reason_code", shipments.findCancelReasonCode(s.orderId()).orElse("UNKNOWN"));
                outbox.write("order.cancelled", "order", String.valueOf(s.orderId()), payload);
            });
            return Outcome.TERMINAL;
        }
        if (r.status() == 409) { // la réservation a déjà été consommée (colis pris au même instant) : remboursé mais stock à reprendre à la main, visible
            persist(s, "COMPENSATION_FAILED", s.steps(), s.reservationId(), s.paymentId(), "REMBOURSE_MAIS_COLIS_PRIS (" + r.str("code") + ") : vérification manuelle", s.attempts() + 1, null, 0);
            return Outcome.TERMINAL;
        }
        return block(s, "RETRY_RELEASE", "inventory a répondu HTTP " + r.status() + " " + r.str("code"));
    }

    // ---- persistance ------------------------------------------------------------------------------------------
    private Outcome block(SagaState s, String action, String error) {
        int attempts = s.attempts() + 1;
        persist(s, s.state(), s.steps(), s.reservationId(), s.paymentId(), error, attempts, action, Math.min(60, 2L * attempts));
        log.warn("commande {} : saga {} bloquée ({}), reprise planifiée {}", s.orderId(), s.state(), error, action);
        return Outcome.BLOCKED;
    }

    private void persist(SagaState s, String state, List<String> steps, UUID reservationId, UUID paymentId, String error, int attempts,
                         String nextAction, long delaySeconds) {
        Integer changed = tx.execute(st -> sagas.compareAndSet(s.id(), s.version(), state, sagaMapper.write(steps), reservationId, paymentId, error, attempts, nextAction, (double) delaySeconds));
        if (changed == null || changed != 1) throw new StaleSagaException();
    }

    /** Change le statut de la commande de façon idempotente : déjà au statut cible = rien à faire ; transition interdite = refus par la base. */
    private void ensureStatus(long orderId, String to, String expectedFrom) {
        String current = orders.lockStatus(orderId).orElseThrow();
        if (current.equals(to)) return;
        orders.updateStatus(orderId, to, expectedFrom);
        String after = orders.findStatus(orderId).orElseThrow();
        if (!after.equals(to)) throw new IllegalStateException("commande " + orderId + " : statut " + current + " au lieu de " + expectedFrom + " avant " + to);
        history.save(new OrderStatusHistory(orders.getReferenceById(orderId), current, to, "orders-service", MDC.get(CorrelationFilter.MDC_KEY)));
    }

    /**
     * Émet le ticket de livraison d'une commande qui vient d'être payée ; sans effet si elle en a déjà un. Une collision de numéro (rarissime) fait tirer un autre numéro :
     * `ON CONFLICT DO NOTHING` évite de faire échouer la transaction.
     */
    private void issueTicket(long orderId) {
        for (int attempt = 0; attempt < 8; attempt++) {
            if (shipments.issueTicket(orderId, TicketNumbers.next(Instant.now(), ThreadLocalRandom.current())) == 1) {
                shipments.issueLines(orderId);
                return;
            }
            if (shipments.existsForOrder(orderId)) return;
        }
        throw new IllegalStateException("commande " + orderId + " : aucun numéro de ticket libre après 8 tirages");
    }

    private static List<String> plus(List<String> steps, String step) {
        List<String> out = new ArrayList<>(steps);
        if (!out.contains(step)) out.add(step);
        return out;
    }
}
