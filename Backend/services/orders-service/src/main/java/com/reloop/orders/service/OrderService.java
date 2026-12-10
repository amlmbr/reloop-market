package com.reloop.orders.service;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Stream;

import com.reloop.common.config.CorrelationFilter;
import com.reloop.common.event.OutboxWriter;
import com.reloop.common.exception.ApiException;
import com.reloop.common.service.IdempotencyService;
import com.reloop.common.service.IdempotencyService.Begin;
import com.reloop.common.service.IdempotencyService.Kind;
import com.reloop.orders.client.CatalogueClient;
import com.reloop.orders.client.CatalogueClient.Product;
import com.reloop.orders.client.DownstreamResponse;
import com.reloop.orders.client.InventoryClient;
import com.reloop.orders.dto.CancelOrderRequest;
import com.reloop.orders.dto.CreateOrderRequest;
import com.reloop.orders.dto.OrderDetailResponse;
import com.reloop.orders.dto.OrderLineRequest;
import com.reloop.orders.dto.OrderLineResponse;
import com.reloop.orders.dto.OrderPageResponse;
import com.reloop.orders.dto.OrderResponse;
import com.reloop.orders.dto.PaymentSessionResponse;
import com.reloop.orders.client.PaymentClient;
import com.reloop.orders.dto.OrderHistoryResponse;
import com.reloop.orders.dto.SagaResponse;
import com.reloop.orders.dto.ShipmentResponse;
import com.reloop.orders.exception.TransientFailure;
import com.reloop.orders.mapper.OrderMapper;
import com.reloop.orders.repository.OfferRepository;
import com.reloop.orders.repository.DeliveryRepository;
import com.reloop.orders.repository.ShipmentRepository;
import com.reloop.orders.repository.OrderRepository;
import com.reloop.orders.repository.SagaRepository;
import com.reloop.orders.security.Caller;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.json.JsonMapper;

/** Cœur d'orders-service : transaction locale de la commande, puis Saga (réservation, paiement, compensation), circuit breaker et reprise. */
@Service
public class OrderService {
    static final String SCOPE = "POST /v1/orders";

    private final OrderRepository orders;
    private final SagaRepository sagas;
    private final TransactionTemplate tx;
    private final IdempotencyService idem;
    private final OutboxWriter outbox;
    private final OrderSagaService saga;
    private final CatalogueClient catalogue;
    private final InventoryClient inventory;
    private final JsonMapper mapper;
    private final boolean simulation;
    private final OfferRepository offers;
    private final ShipmentRepository shipments;
    private final DeliveryRepository deliveries;
    private final PaymentClient payments;

    public OrderService(OrderRepository orders, SagaRepository sagas, TransactionTemplate tx, IdempotencyService idem,
                        OutboxWriter outbox, OrderSagaService saga, CatalogueClient catalogue, InventoryClient inventory, JsonMapper mapper,
                        @Value("${reloop.simulation.enabled:false}") boolean simulation, OfferRepository offers, ShipmentRepository shipments, PaymentClient payments, DeliveryRepository deliveries) {
        this.orders = orders;
        this.sagas = sagas;
        this.tx = tx;
        this.idem = idem;
        this.outbox = outbox;
        this.saga = saga;
        this.catalogue = catalogue;
        this.inventory = inventory;
        this.mapper = mapper;
        this.simulation = simulation;
        this.offers = offers;
        this.shipments = shipments;
        this.deliveries = deliveries;
        this.payments = payments;
    }

    // ---- identité et propriété -----------------------------------------------------------------------------------
    /** Un client connecté n'est QUE le client commercial lié à (iss, sub) de son jeton. Jamais un customer_id fourni par le frontend. */
    public Optional<Long> linkedCustomerId(Jwt jwt) {
        return orders.linkedCustomerId(jwt.getIssuer().toString(), jwt.getSubject());
    }

    // ---- création -------------------------------------------------------------------------------------------------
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
            Map<Integer, Product> products = loadProducts(in.items());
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
            if (!orders.customerExists(in.customerId())) {
                throw new ApiException(422, "CUSTOMER_NOT_FOUND", "client commercial inconnu");
            }
            return in.customerId();
        }
        long own = linkedCustomerId(jwt).orElseThrow(() -> new ApiException(403, "CUSTOMER_NOT_LINKED", "aucun client commercial n'est associé à ce compte"));
        if (in.customerId() != null && in.customerId() != own) throw new ApiException(403, "FORBIDDEN", "commande pour un autre client interdite");
        return own;
    }

    Map<Integer, Product> loadProducts(List<OrderLineRequest> lines) {
        if (new LinkedHashSet<>(lines.stream().map(OrderLineRequest::productId).toList()).size() != lines.size()) {
            throw new ApiException(422, "VALIDATION_ERROR", "un produit ne doit apparaître qu'une fois");
        }
        Map<Integer, Product> out = new LinkedHashMap<>();
        for (OrderLineRequest l : lines) {
            Optional<Product> p;
            try {
                p = catalogue.product(l.productId());
            } catch (TransientFailure e) {
                throw new ApiException(503, "CATALOG_UNAVAILABLE", "catalogue indisponible, réessayez avec la même Idempotency-Key");
            }
            Product prod = p.orElseThrow(() -> new ApiException(422, "PRODUCT_NOT_FOUND", "produit inconnu : " + l.productId()));
            if (!prod.sellable()) throw new ApiException(422, "PRODUCT_UNAVAILABLE", "produit non commandable (archivé ou non publié) : " + l.productId());
            if (!"EUR".equals(prod.currency())) throw new ApiException(422, "VALIDATION_ERROR", "devise non gérée : " + prod.currency());
            out.put(prod.productId(), prod);
        }
        return out;
    }

    /**
     * Prix facturés : prix du catalogue, moins les remises « acheté avec » actives, déclenchées par un autre produit du panier
     * ou par un achat récent du client ({@code customerId} nul : devis du personnel, sans historique).
     */
    List<OfferPricing.Priced> price(List<OrderLineRequest> lines, Map<Integer, Product> products, Long customerId) {
        List<OfferPricing.Line> bought = customerId == null ? List.of()
                : offers.recentlyBought(customerId).stream().map(r -> new OfferPricing.Line(r[0], r[1], r[2])).toList();
        Set<Integer> used = customerId == null ? Set.of() : new HashSet<>(offers.recentlyOrdered(customerId));
        List<Integer> triggers = Stream.concat(products.keySet().stream(), bought.stream().map(OfferPricing.Line::productId)).distinct().toList();
        List<OfferPricing.Offer> active = offers.activeFor(triggers).stream()
                .map(o -> new OfferPricing.Offer(o.triggerProductId(), o.offeredProductId(), o.discountPercent())).toList();
        return OfferPricing.apply(lines.stream().map(l -> new OfferPricing.Line(l.productId(), l.quantity(), products.get(l.productId()).priceCents())).toList(),
                active, bought, used);
    }

    private long createOrder(CreateOrderRequest in, long customerId, Map<Integer, Product> products, String simulate, String actor, String key) {
        return tx.execute(st -> {
            List<OfferPricing.Priced> priced = price(in.items(), products, customerId);
            long total = priced.stream().mapToLong(OfferPricing.Priced::totalCents).sum();
            long id = orders.insertOrder(customerId, total);
            List<Map<String, Object>> eventItems = new ArrayList<>();
            for (OfferPricing.Priced l : priced) {
                Product p = products.get(l.productId());
                orders.insertItem(id, p.productId(), p.sku(), p.name(), l.quantity(), l.unitPriceCents(), l.listPriceCents(), l.discountPercent());
                eventItems.add(Map.of("product_id", p.productId(), "quantity", l.quantity(), "unit_price_cents", l.unitPriceCents()));
            }
            orders.insertHistory(id, null, "PENDING", actor, MDC.get(CorrelationFilter.MDC_KEY));
            List<String> steps = new ArrayList<>();
            if (simulation && simulate != null) steps.add("SIMULATE:" + simulate); // démonstration/tests uniquement
            sagas.insert(UUID.randomUUID(), id, mapper.writeValueAsString(steps));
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
    public OrderResponse order(long id) {
        return orders.find(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "commande introuvable"));
    }

    /** Contrôle d'OBJET : un client ne voit que ses commandes ; celle d'un autre client est « introuvable » (404), pas « interdite ». */
    public OrderDetailResponse detail(long id, Jwt jwt) {
        OrderResponse o = order(id);
        if (!Caller.isStaff(jwt)) {
            Optional<Long> own = linkedCustomerId(jwt);
            if (own.isEmpty() || own.get() != o.customerId()) throw new ApiException(404, "NOT_FOUND", "commande introuvable");
        }
        List<OrderLineResponse> items = orders.items(id);
        List<OrderHistoryResponse> history = orders.history(id);
        SagaResponse sv = orders.sagaView(id).orElse(null);
        ShipmentResponse shipment = shipments.find(id).map(s -> ShipmentTracking.view(o.status(), s, history, deliveries.customerEvents(id))).orElse(null);
        return OrderMapper.toDetail(o, items, history, sv, shipment);
    }

    // ---- annulation avec motif, avant la prise en charge par le livreur --------------------------------------------------
    /**
     * Annule une commande payée tant que le livreur n'a pas pris le colis : le motif est obligatoire. Contrôle d'OBJET : un client n'annule que ses commandes
     * (celle d'un autre est « introuvable »). Naturellement idempotent : rejouer, ou deux demandes simultanées, ne rembourse et ne libère qu'une fois.
     * Le statut passe d'abord à CANCELLING (atomique : la logistique ne peut plus expédier), puis la saga rembourse le paiement simulé et rend le stock.
     */
    /** Propriétaire de la commande ou personnel ; sinon « introuvable » (jamais « interdit » : on ne révèle pas l'existence de la commande d'un autre). */
    private OrderResponse ownedOrder(long id, Jwt jwt) {
        OrderResponse o = order(id);
        if (!Caller.isStaff(jwt)) {
            Optional<Long> own = linkedCustomerId(jwt);
            if (own.isEmpty() || own.get() != o.customerId()) throw new ApiException(404, "NOT_FOUND", "commande introuvable");
        }
        return o;
    }

    /**
     * Page de paiement du fournisseur (Stripe, mode test) pour une commande qui attend son paiement. La saga est d'abord avancée : le paiement est créé chez
     * payment-service puis reste « en attente » tant que le client n'a pas payé. Un paiement simulé n'a pas de page : il est réglé à la création.
     */
    public PaymentSessionResponse paymentSession(long id, String platform, Jwt jwt) {
        OrderResponse o = ownedOrder(id, jwt);
        if (!o.status().equals("PAYMENT_PENDING")) throw new ApiException(409, "NO_PAYMENT_DUE", "cette commande n'attend pas de paiement (état : " + o.status() + ")");
        DownstreamResponse r = payments.paymentByOrder(id);
        if (r.status() == 404) { saga.advance(id); r = payments.paymentByOrder(id); }
        if (r.status() != 200) throw new ApiException(502, "PAYMENT_UNAVAILABLE", "service de paiement indisponible (HTTP " + r.status() + ")");
        if (!"PENDING".equals(r.str("status"))) throw new ApiException(409, "NO_PAYMENT_DUE", "le paiement de cette commande n'est pas en attente (état : " + r.str("status") + ")");
        DownstreamResponse s = payments.checkoutSession(java.util.UUID.fromString(r.str("id")), platform);
        if (s.status() != 200 && s.status() != 201) throw new ApiException(s.status() == 409 ? 409 : 502, s.status() == 409 ? "NO_PAYMENT_DUE" : "PAYMENT_UNAVAILABLE",
                "page de paiement indisponible (" + s.str("code") + ")");
        return new PaymentSessionResponse(s.str("provider"), s.str("checkout_url"), s.str("checkout_expires_at"));
    }

    /** Retour de la page de paiement : relit le paiement chez le fournisseur et fait avancer la commande tout de suite (sinon la reprise planifiée s'en charge). */
    public OrderDetailResponse paymentCheck(long id, Jwt jwt) {
        ownedOrder(id, jwt);
        saga.advance(id);
        return detail(id, jwt);
    }

    public OrderDetailResponse cancel(long id, CancelOrderRequest in, Jwt jwt) {
        OrderResponse o = order(id);
        if (!Caller.isStaff(jwt)) {
            Optional<Long> own = linkedCustomerId(jwt);
            if (own.isEmpty() || own.get() != o.customerId()) throw new ApiException(404, "NOT_FOUND", "commande introuvable");
        }
        if ("OTHER".equals(in.reasonCode()) && (in.reasonText() == null || in.reasonText().isBlank())) {
            throw new ApiException(422, "VALIDATION_ERROR", "motif « autre » : précisez le motif dans reason_text");
        }
        if (o.status().equals("CANCELLING") || o.status().equals("CANCELLED")) return detail(id, jwt);       // rejeu : état déjà atteint
        var shipment = shipments.find(id).orElseThrow(() -> new ApiException(409, "NOT_CANCELLABLE", "aucun envoi pour cette commande : elle n'a pas été payée"));
        if (!ShipmentTracking.canCancel(o.status(), shipment)) {
            String why = switch (shipment.status()) {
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
                orders.insertHistory(id, o.status(), "CANCELLING", jwt.getSubject(), MDC.get(CorrelationFilter.MDC_KEY));
            });
        } catch (ApiException e) {
            OrderResponse now = order(id);                                                                       // deux annulations simultanées : la perdante constate l'état atteint
            if (e.code().equals("NOT_CANCELLABLE") && (now.status().equals("CANCELLING") || now.status().equals("CANCELLED"))) return detail(id, jwt);
            throw e;
        }
        saga.advance(id);
        return detail(id, jwt);
    }

    public OrderPageResponse list(Jwt jwt, String status, OffsetDateTime from, OffsetDateTime to, String sort, int page, int pageSize) {
        Long customerId = null;
        if (!Caller.isStaff(jwt)) {
            Optional<Long> own = linkedCustomerId(jwt);
            if (own.isEmpty()) return new OrderPageResponse(List.of(), 0, page, pageSize);
            customerId = own.get();
        }
        String orderBy = switch (sort == null ? "created_desc" : sort) {
            case "created_asc" -> "created_at ASC, id ASC";
            case "total_desc" -> "total_cents DESC, id DESC";
            case "total_asc" -> "total_cents ASC, id ASC";
            case "created_desc" -> "created_at DESC, id DESC";
            default -> throw new ApiException(422, "VALIDATION_ERROR", "tri inconnu");
        };
        return orders.page(customerId, status, from, to, orderBy, page, pageSize);
    }

    // ---- logistique : PAID -> PREPARING -> SHIPPED -> DELIVERED ----------------------------------------------------
    public OrderResponse transition(long id, String to, Jwt jwt) {
        if (!to.equals("PREPARING") && !to.equals("SHIPPED") && !to.equals("DELIVERED")) {
            throw new ApiException(422, "VALIDATION_ERROR", "transition manuelle autorisée vers PREPARING, SHIPPED ou DELIVERED");
        }
        return advance(id, to, jwt.getSubject(), null);
    }

    /**
     * Fait avancer la commande (PREPARING, SHIPPED, DELIVERED ou RETURNED) : expédition = consommation du stock réservé, une seule fois. `inTx` : traitement local exécuté dans la MÊME
     * transaction que le changement de statut (événements et preuves de livraison) ; il n'est pas rejoué si la commande est déjà dans l'état visé.
     */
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
        if (to.equals("SHIPPED")) { // l'expédition consomme le stock réservé (physique et réservé décrémentés une fois)
            UUID rid = sagas.reservationIdOf(id);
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
                orders.insertHistory(id, from, to, actor, MDC.get(CorrelationFilter.MDC_KEY));
                if (inTx != null) {
                    if (to.equals("SHIPPED")) shipments.markPickedUp(id);
                    if (to.equals("DELIVERED")) shipments.markDelivered(id);
                    inTx.run();
                } else {
                    // chemin historique : la logistique expédie ou livre directement (sans livreur affecté) ; l'événement est tout de même tracé
                    if (to.equals("SHIPPED") && shipments.markPickedUp(id) == 1) shipments.recordEvent(id, "PICKED_UP", null, "PICKED_UP", actor, "logistics", null, "expédition directe");
                    if (to.equals("DELIVERED") && shipments.markDelivered(id) == 1) shipments.recordEvent(id, "DELIVERED", null, "DELIVERED", actor, "logistics", null, "livraison confirmée par la logistique");
                }
            }
        });
        return order(id);
    }

    // ---- diagnostic ------------------------------------------------------------------------------------------------
    public List<Map<String, Object>> openSagas() {
        return orders.openSagas();
    }
}
