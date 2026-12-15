package com.reloop.orders.service;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.Collectors;

import com.reloop.common.config.CorrelationFilter;
import com.reloop.common.event.OutboxWriter;
import com.reloop.common.exception.ApiException;
import com.reloop.common.service.IdempotencyService;
import com.reloop.common.service.IdempotencyService.Begin;
import com.reloop.common.service.IdempotencyService.Kind;
import com.reloop.orders.client.CatalogueClient.Product;
import com.reloop.orders.client.DownstreamResponse;
import com.reloop.orders.client.InventoryClient;
import com.reloop.orders.client.PaymentClient;
import com.reloop.orders.dto.CancelOrderRequest;
import com.reloop.orders.dto.CreateOrderRequest;
import com.reloop.orders.dto.OrderDetailResponse;
import com.reloop.orders.dto.OrderHistoryResponse;
import com.reloop.orders.dto.OrderLineResponse;
import com.reloop.orders.dto.OrderPageResponse;
import com.reloop.orders.dto.OrderResponse;
import com.reloop.orders.dto.PaymentSessionResponse;
import com.reloop.orders.dto.SagaResponse;
import com.reloop.orders.dto.ShipmentResponse;
import com.reloop.orders.entity.Order;
import com.reloop.orders.entity.OrderStatusHistory;
import com.reloop.orders.exception.TransientFailure;
import com.reloop.orders.mapper.DeliveryMapper;
import com.reloop.orders.mapper.OrderMapper;
import com.reloop.orders.mapper.SagaMapper;
import com.reloop.orders.repository.CustomerRepository;
import com.reloop.orders.repository.OrderItemRepository;
import com.reloop.orders.repository.OrderRepository;
import com.reloop.orders.repository.OrderStatusHistoryRepository;
import com.reloop.orders.repository.SagaRepository;
import com.reloop.orders.repository.ShipmentEventRepository;
import com.reloop.orders.repository.ShipmentRepository;
import com.reloop.orders.security.Caller;
import lombok.RequiredArgsConstructor;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.json.JsonMapper;

/**
 * Cœur d'orders-service : transaction locale de la commande, puis saga (réservation, paiement, compensation) avec circuit breaker et reprise.
 * Transactions : programmatiques (TransactionTemplate) partout où un appel HTTP à un autre service s'intercale ; une transaction ne reste JAMAIS ouverte pendant un appel
 * réseau. @Transactional(readOnly) sur les lectures. La saga, pas @Transactional, assure la cohérence entre services (étapes idempotentes, compensations).
 */
@Service
@RequiredArgsConstructor
public class OrderServiceImpl implements OrderService {
    static final String SCOPE = "POST /v1/orders";
    private static final List<String> CUSTOMER_VISIBLE_EVENTS = List.of("READY", "ASSIGNED", "IN_DELIVERY", "FAILED_ATTEMPT", "RETURN_STARTED", "RETURNED");

    private final OrderRepository orders;
    private final OrderItemRepository orderItems;
    private final OrderStatusHistoryRepository history;
    private final CustomerRepository customers;
    private final SagaRepository sagas;
    private final ShipmentRepository shipments;
    private final ShipmentEventRepository shipmentEvents;
    private final TransactionTemplate tx;
    private final IdempotencyService idem;
    private final OutboxWriter outbox;
    private final OrderSagaService saga;
    private final PricingService pricing;
    private final InventoryClient inventory;
    private final PaymentClient payments;
    private final JsonMapper mapper;
    private final SagaMapper sagaMapper;
    private final DeliveryMapper deliveryMapper;
    @Value("${reloop.simulation.enabled:false}")
    private final boolean simulation;

    // ---- identité et propriété -----------------------------------------------------------------------------------
    @Override
    @Transactional(readOnly = true)
    public Optional<Long> linkedCustomerId(Jwt jwt) {
        return customers.findLinkedCustomerId(jwt.getIssuer().toString(), jwt.getSubject());
    }

    // ---- création -------------------------------------------------------------------------------------------------
    @Override
    public ResponseEntity<String> create(CreateOrderRequest in, String key, Jwt jwt, String simulate) {
        long customerId = resolveCustomer(in, jwt);
        String actor = jwt.getSubject();
        Begin b = tx.execute(st -> idem.begin(SCOPE, actor, key, in));
        if (b.kind() == Kind.REPLAY) {
            return ResponseEntity.status(200).contentType(MediaType.APPLICATION_JSON).header("Idempotent-Replay", "true").body(b.body());
        }
        if (b.kind() == Kind.IN_PROGRESS) {
            if (b.body() != null) { // la commande a déjà été créée par une exécution interrompue : on la reprend sans rien dupliquer
                @SuppressWarnings("unchecked") Map<String, Object> partial = mapper.readValue(b.body(), Map.class);
                long orderId = ((Number) partial.get("order_id")).longValue();
                if (!saga.abandoned(orderId)) { // l'exécution d'origine est toujours en cours : on ne la double pas
                    throw new ApiException(409, "REQUEST_IN_PROGRESS", "une requête avec cette clé est en cours de traitement");
                }
                saga.advance(orderId);
                return finish(actor, key, orderId, true);
            }
            throw new ApiException(409, "REQUEST_IN_PROGRESS", "une requête avec cette clé est en cours de traitement");
        }
        long orderId;
        try {
            Map<Integer, Product> products = pricing.loadProducts(in.items());
            orderId = createOrder(in, customerId, products, simulate, actor, key);
        } catch (RuntimeException e) { // échec AVANT tout effet métier : la clé est abandonnée, la requête reste rejouable
            tx.executeWithoutResult(st -> idem.release(SCOPE, actor, key));
            throw e;
        }
        saga.advance(orderId);
        return finish(actor, key, orderId, false);
    }

    private ResponseEntity<String> finish(String actor, String key, long orderId, boolean resumed) {
        OrderResponse view = order(orderId);
        String json = mapper.writeValueAsString(view);
        tx.executeWithoutResult(st -> idem.complete(SCOPE, actor, key, 201, view));
        var response = ResponseEntity.status(resumed ? 200 : 201).contentType(MediaType.APPLICATION_JSON);
        if (!resumed) response.header(HttpHeaders.LOCATION, view.selfHref());
        return response.body(json);
    }

    private long resolveCustomer(CreateOrderRequest in, Jwt jwt) {
        if (Caller.hasRole(jwt, "admin") || Caller.hasRole(jwt, "sales")) {
            if (in.customerId() == null) throw new ApiException(422, "VALIDATION_ERROR", "customer_id obligatoire pour le personnel");
            if (!customers.existsById(in.customerId())) {
                throw new ApiException(422, "CUSTOMER_NOT_FOUND", "client commercial inconnu");
            }
            return in.customerId();
        }
        long own = linkedCustomerId(jwt).orElseThrow(() -> new ApiException(403, "CUSTOMER_NOT_LINKED", "aucun client commercial n'est associé à ce compte"));
        if (in.customerId() != null && in.customerId() != own) throw new ApiException(403, "FORBIDDEN", "commande pour un autre client interdite");
        return own;
    }

    /** UNE transaction locale : commande, lignes, historique, saga, événement d'outbox et point de reprise de l'idempotence réussissent ou échouent ensemble. */
    private long createOrder(CreateOrderRequest in, long customerId, Map<Integer, Product> products, String simulate, String actor, String key) {
        return tx.execute(st -> {
            List<OfferPricing.Priced> priced = pricing.price(in.items(), products, customerId);
            long total = priced.stream().mapToLong(OfferPricing.Priced::totalCents).sum();
            Order order = Order.create(customers.getReferenceById(customerId), total);
            List<Map<String, Object>> eventItems = new ArrayList<>();
            for (OfferPricing.Priced l : priced) {
                Product p = products.get(l.productId());
                order.addItem(p.productId(), p.sku(), p.name(), l.quantity(), l.unitPriceCents(), l.listPriceCents(), l.discountPercent());
                eventItems.add(Map.of("product_id", p.productId(), "quantity", l.quantity(), "unit_price_cents", l.unitPriceCents()));
            }
            orders.saveAndFlush(order);   // INSERT de la commande (le déclencheur impose le statut PENDING) puis de ses lignes
            long id = order.getId();
            history.save(new OrderStatusHistory(order, null, "PENDING", actor, MDC.get(CorrelationFilter.MDC_KEY)));
            List<String> steps = new ArrayList<>();
            if (simulation && simulate != null) steps.add("SIMULATE:" + simulate); // démonstration/tests uniquement
            sagas.start(UUID.randomUUID(), id, sagaMapper.write(steps));
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("order_id", id);
            payload.put("customer_id", customerId);
            payload.put("total_cents", total);
            payload.put("currency", "EUR");
            payload.put("items", eventItems);
            outbox.write("order.created", "order", String.valueOf(id), payload);
            idem.checkpoint(SCOPE, actor, key, Map.of("order_id", id)); // reprise possible si le processus s'arrête ici
            return id;
        });
    }

    // ---- lecture --------------------------------------------------------------------------------------------------
    @Override
    @Transactional(readOnly = true)
    public OrderResponse order(long id) {
        return orders.findResponse(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "commande introuvable"));
    }

    /** Propriétaire de la commande ou personnel ; sinon « introuvable » (jamais « interdit » : on ne révèle pas l'existence de la commande d'un autre). */
    private OrderResponse ownedOrder(long id, Jwt jwt) {
        OrderResponse o = order(id);
        if (!Caller.isStaff(jwt)) {
            Optional<Long> own = linkedCustomerId(jwt);
            if (own.isEmpty() || own.get() != o.customerId()) throw new ApiException(404, "NOT_FOUND", "commande introuvable");
        }
        return o;
    }

    @Override
    @Transactional(readOnly = true)
    public OrderDetailResponse detail(long id, Jwt jwt) {
        OrderResponse o = ownedOrder(id, jwt);
        List<OrderLineResponse> items = orderItems.linesOf(id);
        List<OrderHistoryResponse> hist = history.historyOf(id);
        SagaResponse sv = sagas.findView(id).map(sagaMapper::toResponse).orElse(null);
        ShipmentResponse shipment = shipments.findSummary(id)
                .map(s -> ShipmentTracking.view(o.status(), s, hist, shipmentEvents.findByOrderAndTypes(id, CUSTOMER_VISIBLE_EVENTS).stream().map(deliveryMapper::toTracking).toList()))
                .orElse(null);
        return OrderMapper.toDetail(o, items, hist, sv, shipment);
    }

    @Override
    @Transactional(readOnly = true)
    public OrderPageResponse list(Jwt jwt, String status, OffsetDateTime from, OffsetDateTime to, String sort, int page, int pageSize) {
        Long customerId = null;
        if (!Caller.isStaff(jwt)) {
            Optional<Long> own = linkedCustomerId(jwt);
            if (own.isEmpty()) return new OrderPageResponse(List.of(), 0, page, pageSize);
            customerId = own.get();
        }
        // Tri : liste blanche fixée ici, jamais une valeur du client.
        Sort order = switch (sort == null ? "created_desc" : sort) {
            case "created_asc" -> Sort.by(Sort.Order.asc("createdAt"), Sort.Order.asc("id"));
            case "total_desc" -> Sort.by(Sort.Order.desc("totalCents"), Sort.Order.desc("id"));
            case "total_asc" -> Sort.by(Sort.Order.asc("totalCents"), Sort.Order.asc("id"));
            case "created_desc" -> Sort.by(Sort.Order.desc("createdAt"), Sort.Order.desc("id"));
            default -> throw new ApiException(422, "VALIDATION_ERROR", "tri inconnu");
        };
        final Long forCustomer = customerId;
        Specification<Order> spec = Specification.<Order>unrestricted()
                .and((r, q, cb) -> forCustomer == null ? null : cb.equal(r.get("customer").get("id"), forCustomer))
                .and((r, q, cb) -> status == null ? null : cb.equal(r.get("status"), status))
                .and((r, q, cb) -> from == null ? null : cb.greaterThanOrEqualTo(r.<OffsetDateTime>get("createdAt"), from))
                .and((r, q, cb) -> to == null ? null : cb.lessThan(r.<OffsetDateTime>get("createdAt"), to));
        Page<Order> result = orders.findAll(spec, PageRequest.of(page - 1, pageSize, order));
        // Les numéros de ticket de TOUTE la page en une requête (pas une requête par commande).
        Map<Long, String> tickets = result.isEmpty() ? Map.of()
                : orders.ticketsOf(result.getContent().stream().map(Order::getId).toList()).stream().collect(Collectors.toMap(t -> t.getOrderId(), t -> t.getTicketNumber()));
        return new OrderPageResponse(result.getContent().stream().map(o -> OrderMapper.toResponse(o, tickets)).toList(), result.getTotalElements(), page, pageSize);
    }

    // ---- paiement hébergé, annulation ---------------------------------------------------------------------------------
    @Override
    public PaymentSessionResponse paymentSession(long id, String platform, Jwt jwt) {
        OrderResponse o = ownedOrder(id, jwt);
        if (!o.status().equals("PAYMENT_PENDING")) throw new ApiException(409, "NO_PAYMENT_DUE", "cette commande n'attend pas de paiement (état : " + o.status() + ")");
        DownstreamResponse r = payments.paymentByOrder(id);
        if (r.status() == 404) { saga.advance(id); r = payments.paymentByOrder(id); }
        if (r.status() != 200) throw new ApiException(502, "PAYMENT_UNAVAILABLE", "service de paiement indisponible (HTTP " + r.status() + ")");
        if (!"PENDING".equals(r.str("status"))) throw new ApiException(409, "NO_PAYMENT_DUE", "le paiement de cette commande n'est pas en attente (état : " + r.str("status") + ")");
        DownstreamResponse s = payments.checkoutSession(UUID.fromString(r.str("id")), platform);
        if (s.status() != 200 && s.status() != 201) throw new ApiException(s.status() == 409 ? 409 : 502, s.status() == 409 ? "NO_PAYMENT_DUE" : "PAYMENT_UNAVAILABLE",
                "page de paiement indisponible (" + s.str("code") + ")");
        return new PaymentSessionResponse(s.str("provider"), s.str("checkout_url"), s.str("checkout_expires_at"));
    }

    @Override
    public OrderDetailResponse paymentCheck(long id, Jwt jwt) {
        ownedOrder(id, jwt);
        saga.advance(id);
        return detail(id, jwt);
    }

    /**
     * Annule une commande payée tant que le livreur n'a pas pris le colis : le motif est obligatoire. Contrôle d'OBJET : un client n'annule que ses commandes. Naturellement
     * idempotent : rejouer, ou deux demandes simultanées, ne rembourse et ne libère qu'une fois. Le statut passe d'abord à CANCELLING (atomique : la logistique ne peut plus
     * expédier), puis la saga rembourse le paiement simulé et rend le stock.
     */
    @Override
    public OrderDetailResponse cancel(long id, CancelOrderRequest in, Jwt jwt) {
        OrderResponse o = ownedOrder(id, jwt);
        if ("OTHER".equals(in.reasonCode()) && (in.reasonText() == null || in.reasonText().isBlank())) {
            throw new ApiException(422, "VALIDATION_ERROR", "motif « autre » : précisez le motif dans reason_text");
        }
        if (o.status().equals("CANCELLING") || o.status().equals("CANCELLED")) return detail(id, jwt);       // rejeu : état déjà atteint
        var shipment = shipments.findSummary(id).orElseThrow(() -> new ApiException(409, "NOT_CANCELLABLE", "aucun envoi pour cette commande : elle n'a pas été payée"));
        if (!ShipmentTracking.canCancel(o.status(), shipment)) {
            String why = switch (shipment.getStatus()) {
                case "PICKED_UP", "IN_DELIVERY", "FAILED_ATTEMPT", "RETURNING", "RETURNED" -> "le livreur a déjà pris le colis : l'annulation n'est plus possible";
                case "DELIVERED" -> "la commande est déjà livrée";
                default -> "annulation impossible dans l'état " + o.status();
            };
            throw new ApiException(409, "NOT_CANCELLABLE", why);
        }
        String text = in.reasonText() == null || in.reasonText().isBlank() ? null : in.reasonText().strip();
        try {
            tx.executeWithoutResult(st -> {
                if (orders.updateStatus(id, "CANCELLING", o.status()) != 1) throw new ApiException(409, "NOT_CANCELLABLE", "la commande vient de changer d'état");
                if (shipments.requestCancel(id, in.reasonCode(), text, jwt.getSubject()) != 1) throw new ApiException(409, "NOT_CANCELLABLE", "l'envoi ne peut plus être annulé");
                if (!saga.beginCancellation(id)) throw new ApiException(409, "NOT_CANCELLABLE", "cette commande n'a pas de saga terminée : annulation impossible");
                history.save(new OrderStatusHistory(orders.getReferenceById(id), o.status(), "CANCELLING", jwt.getSubject(), MDC.get(CorrelationFilter.MDC_KEY)));
            });
        } catch (ApiException e) {
            OrderResponse now = order(id);                                                                       // deux annulations simultanées : la perdante constate l'état atteint
            if (e.code().equals("NOT_CANCELLABLE") && (now.status().equals("CANCELLING") || now.status().equals("CANCELLED"))) return detail(id, jwt);
            throw e;
        }
        saga.advance(id);
        return detail(id, jwt);
    }

    // ---- logistique : PAID -> PREPARING -> SHIPPED -> DELIVERED ----------------------------------------------------
    @Override
    public OrderResponse transition(long id, String to, Jwt jwt) {
        if (!to.equals("PREPARING") && !to.equals("SHIPPED") && !to.equals("DELIVERED")) {
            throw new ApiException(422, "VALIDATION_ERROR", "transition manuelle autorisée vers PREPARING, SHIPPED ou DELIVERED");
        }
        return advance(id, to, jwt.getSubject(), null);
    }

    @Override
    public OrderResponse advance(long id, String to, String actor, Runnable inTx) {
        String from = switch (to) {
            case "PREPARING" -> "PAID";
            case "SHIPPED" -> "PREPARING";
            case "DELIVERED" -> "SHIPPED";
            case "RETURNED" -> "SHIPPED";
            default -> throw new ApiException(422, "VALIDATION_ERROR", "transition vers " + to + " non prise en charge");
        };
        OrderResponse o = order(id);
        if (o.status().equals(to)) return o; // rejeu idempotent
        if (!o.status().equals(from)) throw new ApiException(409, "INVALID_TRANSITION", "transition " + o.status() + " -> " + to + " interdite");
        if (to.equals("SHIPPED")) { // l'expédition consomme le stock réservé (physique et réservé décrémentés une fois) : appel à stock-service, HORS transaction
            UUID rid = sagas.findReservationId(id).orElse(null);
            DownstreamResponse r;
            try {
                r = inventory.consume(rid);
            } catch (TransientFailure e) {
                throw new ApiException(503, "INVENTORY_UNAVAILABLE", "stock indisponible, réessayez");
            }
            if (r.status() != 200) throw new ApiException(409, "SHIPMENT_REFUSED", "expédition refusée par inventory (" + r.str("code") + ")");
        }
        tx.executeWithoutResult(st -> {
            int n = orders.updateStatus(id, to, from);
            if (n == 1) {
                history.save(new OrderStatusHistory(orders.getReferenceById(id), from, to, actor, MDC.get(CorrelationFilter.MDC_KEY)));
                if (inTx != null) {
                    if (to.equals("SHIPPED")) shipments.markPickedUp(id);
                    if (to.equals("DELIVERED")) shipments.markDelivered(id);
                    inTx.run();
                } else {
                    // chemin historique : la logistique expédie ou livre directement (sans livreur affecté) ; l'événement est tout de même tracé
                    if (to.equals("SHIPPED") && shipments.markPickedUp(id) == 1) shipmentEvents.appendForOrder(id, "PICKED_UP", null, "PICKED_UP", actor, "logistics", null, "expédition directe");
                    if (to.equals("DELIVERED") && shipments.markDelivered(id) == 1) shipmentEvents.appendForOrder(id, "DELIVERED", null, "DELIVERED", actor, "logistics", null, "livraison confirmée par la logistique");
                }
            }
        });
        return order(id);
    }

    // ---- diagnostic ------------------------------------------------------------------------------------------------
    @Override
    @Transactional(readOnly = true)
    public List<Map<String, Object>> openSagas() {
        return sagas.findOpen(PageRequest.of(0, 100)).stream().map(s -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("order_id", s.getOrderId());
            m.put("state", s.getState());
            m.put("next_action", s.getNextAction());
            m.put("last_error", s.getLastError());
            m.put("attempts", s.getAttempts());
            return m;
        }).toList();
    }
}
