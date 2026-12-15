package com.reloop.orders.persistence;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicLong;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.OrdersApplication;
import com.reloop.orders.client.CatalogueClient;
import com.reloop.orders.client.CatalogueClient.Product;
import com.reloop.orders.client.DownstreamResponse;
import com.reloop.orders.client.InventoryClient;
import com.reloop.orders.client.PaymentClient;
import com.reloop.orders.dto.AssignRequest;
import com.reloop.orders.dto.CancelOrderRequest;
import com.reloop.orders.dto.CartActivityRequest;
import com.reloop.orders.dto.ConfirmDeliveryRequest;
import com.reloop.orders.dto.CreateCourierRequest;
import com.reloop.orders.dto.CreateCustomerRequest;
import com.reloop.orders.dto.CreateOrderRequest;
import com.reloop.orders.dto.IncidentRequest;
import com.reloop.orders.dto.OfferRequest;
import com.reloop.orders.dto.OrderDetailResponse;
import com.reloop.orders.dto.OrderLineRequest;
import com.reloop.orders.dto.PublishOffersRequest;
import com.reloop.orders.exception.TransientFailure;
import com.reloop.orders.repository.SagaRepository;
import com.reloop.orders.service.CartService;
import com.reloop.orders.service.CustomerService;
import com.reloop.orders.service.DeliveryService;
import com.reloop.orders.service.DeliveryStateMachine;
import com.reloop.orders.service.OfferService;
import com.reloop.orders.service.OrderService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import tools.jackson.databind.json.JsonMapper;

/**
 * orders-service au complet (contexte Spring réel, mappage VALIDÉ contre le schéma Flyway réel, rôle orders_svc) ; les trois services voisins (catalogue, stock, paiement)
 * sont simulés. Prouve : création idempotente + saga (réservation, paiement, confirmation, ticket), refus de stock, paiement refusé et compensation, résultat inconnu
 * réconcilié, annulation avec remboursement, transitions logistiques, livraison de bout en bout (affectation, prise en charge, incident, confirmation), pagination,
 * droits d'objet, offres et remises, activité du panier, bail de la saga (un seul gagnant) et événements d'outbox.
 */
@SpringBootTest(classes = OrdersApplication.class, properties = {"spring.jpa.hibernate.ddl-auto=validate", "reloop.saga.reconcile-delay-ms=3600000",
        "reloop.simulation.enabled=true", "reloop.idempotency.purge-delay-ms=3600000"})
@EnabledIfEnvironmentVariable(named = SandboxDatabase.URL_VARIABLE, matches = ".+")
class OrdersServiceIntegrationTest {
    @DynamicPropertySource
    static void database(DynamicPropertyRegistry registry) {
        SandboxDatabase.register(registry);
    }

    @Autowired OrderService orders;
    @Autowired CustomerService customers;
    @Autowired DeliveryService deliveries;
    @Autowired OfferService offers;
    @Autowired CartService carts;
    @Autowired SagaRepository sagas;
    @Autowired JdbcTemplate jdbc;
    @Autowired JsonMapper json;
    @MockitoBean CatalogueClient catalogue;
    @MockitoBean InventoryClient inventory;
    @MockitoBean PaymentClient payment;

    private static final AtomicLong SEQ = new AtomicLong(1000 + (System.nanoTime() % 100_000L) * 10);

    private static Jwt jwt(String subject, String... roles) {
        return Jwt.withTokenValue("t").header("alg", "none").subject(subject).issuer("http://issuer").claim("roles", List.of(roles))
                .issuedAt(Instant.now()).expiresAt(Instant.now().plusSeconds(600)).build();
    }

    private final Jwt staff = jwt("staff-" + SEQ.incrementAndGet(), "admin");

    @BeforeEach
    void mocks() {
        when(catalogue.product(anyInt())).thenAnswer(i -> Optional.of(new Product(i.getArgument(0), "SKU-" + i.getArgument(0), "Produit " + i.getArgument(0), 10_000, "EUR", "ACTIVE", "PUBLISHED")));
        when(inventory.reserve(anyLong(), anyList(), anyString(), any())).thenAnswer(i -> new DownstreamResponse(201, Map.of("id", UUID.randomUUID().toString())));
        when(inventory.confirm(any())).thenReturn(new DownstreamResponse(200, Map.of()));
        when(inventory.consume(any())).thenReturn(new DownstreamResponse(200, Map.of()));
        when(inventory.release(any(), anyString())).thenReturn(new DownstreamResponse(200, Map.of()));
        when(payment.pay(anyLong(), anyLong(), anyString(), anyString(), anyBoolean(), any(), any()))
                .thenAnswer(i -> new DownstreamResponse(201, Map.of("status", "SUCCEEDED", "id", UUID.randomUUID().toString())));
        when(payment.refund(any(), anyString(), anyString())).thenReturn(new DownstreamResponse(200, Map.of()));
    }

    private long customer(String postalCode) {
        long n = SEQ.incrementAndGet();
        return customers.create(new CreateCustomerRequest("Atelier " + n, "Contact", "client" + n + "@exemple.test", "0102030405", "1 rue du Test", postalCode, "Paris", "fr")).id();
    }

    private static CreateOrderRequest order(Long customerId, int... products) {
        return new CreateOrderRequest(customerId, Arrays.stream(products).mapToObj(p -> new OrderLineRequest(p, 2)).toList());
    }

    private static String key(String prefix) {
        return prefix + "-" + SEQ.incrementAndGet() + "-xxxxxxxx";
    }

    private long create(long customerId, String key, String simulate, int... products) throws Exception {
        ResponseEntity<String> r = orders.create(order(customerId, products), key, staff, simulate);
        return ((Number) json.readValue(r.getBody(), Map.class).get("id")).longValue();
    }

    private String status(long orderId) {
        return orders.order(orderId).status();
    }

    private int count(String sql, Object... args) {
        return jdbc.queryForObject(sql, Integer.class, args);
    }

    private long paidOrder(long customerId, int... products) throws Exception {
        long id = create(customerId, key("paid"), null, products);
        assertEquals("PAID", status(id));
        return id;
    }

    private long ready(long orderId, Jwt logistics) {
        orders.transition(orderId, "PREPARING", staff);
        long shipment = jdbc.queryForObject("SELECT id FROM shipments WHERE order_id = ?", Long.class, orderId);
        deliveries.markReady(shipment, logistics, null);
        return shipment;
    }

    // ---- clients ---------------------------------------------------------------------------------------------------
    @Test
    void customersAreCreatedListedAndUnique() {
        long n = SEQ.incrementAndGet();
        var created = customers.create(new CreateCustomerRequest(" Zèbre " + n + " ", null, " Contact" + n + "@Exemple.TEST ", null, null, null, null, null));
        assertEquals("Zèbre " + n, created.companyName());
        assertEquals("contact" + n + "@exemple.test", created.email());
        assertEquals("FR", created.countryCode());
        assertFalse(created.linkedAccount());
        assertNotNull(created.createdAt());
        assertEquals("CUSTOMER_EXISTS", assertThrows(ApiException.class, () -> customers.create(new CreateCustomerRequest("X", null, "contact" + n + "@exemple.test", null, null, null, null, null))).code());
        assertEquals("VALIDATION_ERROR", assertThrows(ApiException.class, () -> customers.create(new CreateCustomerRequest("X", null, "autre" + n + "@exemple.test", null, null, null, null, "FRA"))).code());
        assertEquals(created.id(), customers.get(created.id()).id());
        assertEquals("NOT_FOUND", assertThrows(ApiException.class, () -> customers.get(987_654_321L)).code());
        var page = customers.list("zèbre " + n, 1, 10);
        assertEquals(1, page.total());
        assertEquals(created.id(), page.items().get(0).id());
        assertTrue(customers.list(null, 1, 2).items().size() <= 2);
    }

    // ---- commande et saga --------------------------------------------------------------------------------------------
    @Test
    void orderIsCreatedIdempotentlyAndTheSagaCompletesIt() throws Exception {
        long c = customer("75001");
        String key = key("create");
        CreateOrderRequest request = order(c, 11, 12);
        ResponseEntity<String> first = orders.create(request, key, staff, null);
        assertEquals(201, first.getStatusCode().value());
        assertNotNull(first.getHeaders().getLocation());
        long id = ((Number) json.readValue(first.getBody(), Map.class).get("id")).longValue();
        assertEquals("PAID", status(id));
        ResponseEntity<String> replay = orders.create(request, key, staff, null);
        assertEquals(200, replay.getStatusCode().value());
        assertEquals("true", replay.getHeaders().getFirst("Idempotent-Replay"));
        // la réponse rejouée est le document jsonb mémorisé : même contenu, la base ne conserve ni l'ordre des clés ni les espaces
        assertEquals(json.readTree(first.getBody()), json.readTree(replay.getBody()));
        assertEquals("IDEMPOTENCY_KEY_REUSED", assertThrows(ApiException.class, () -> orders.create(order(c, 11), key, staff, null)).code());
        assertEquals(1, count("SELECT count(*) FROM orders WHERE customer_id = ?", c));

        OrderDetailResponse d = orders.detail(id, staff);
        assertEquals("PAID", d.status());
        assertEquals(40_000, d.totalCents());                                    // 2 lignes de 2 × 100,00 EUR : prix lus au catalogue
        assertEquals(List.of(11, 12), d.items().stream().map(i -> i.productId()).toList());
        assertEquals(20_000, d.items().get(0).lineTotalCents());                  // colonne générée par la base
        assertEquals(List.of("PENDING", "STOCK_RESERVED", "PAYMENT_PENDING", "PAID"), d.history().stream().map(h -> h.toStatus()).toList());
        assertEquals("COMPLETED", d.saga().state());
        assertTrue(d.saga().steps().containsAll(List.of("STOCK_RESERVED", "PAYMENT_SUCCEEDED", "RESERVATION_CONFIRMED")));
        assertNotNull(d.saga().reservationId());
        assertNotNull(d.saga().paymentId());
        assertNotNull(d.shipment());
        assertTrue(d.shipment().ticketNumber().matches("LIV-[0-9]{8}-[A-Z0-9]{6}"));
        assertTrue(d.shipment().canCancel());
        assertEquals(2, count("SELECT count(*) FROM shipment_lines l JOIN shipments s ON s.id = l.shipment_id WHERE s.order_id = ? AND l.quantity = 2", id));
        assertEquals(1, count("SELECT count(*) FROM outbox_events WHERE event_type = 'order.created' AND aggregate_id = ?", String.valueOf(id)));
        assertEquals(orders.order(id).ticketNumber(), d.shipment().ticketNumber());
    }

    @Test
    void insufficientStockCancelsTheOrderWithoutPayment() throws Exception {
        long c = customer("75002");
        when(inventory.reserve(anyLong(), anyList(), anyString(), any())).thenReturn(new DownstreamResponse(409, Map.of("code", "INSUFFICIENT_STOCK", "detail", "stock insuffisant")));
        long id = create(c, key("stock"), null, 21);
        OrderDetailResponse d = orders.detail(id, staff);
        assertEquals("CANCELLED", d.status());
        assertEquals("FAILED", d.saga().state());
        assertNull(d.shipment());
        assertEquals(List.of("PENDING", "CANCELLED"), d.history().stream().map(h -> h.toStatus()).toList());
    }

    @Test
    void declinedPaymentCompensatesByReleasingTheStock() throws Exception {
        long c = customer("75003");
        when(payment.pay(anyLong(), anyLong(), anyString(), anyString(), anyBoolean(), any(), any()))
                .thenReturn(new DownstreamResponse(201, Map.of("status", "DECLINED", "id", UUID.randomUUID().toString())));
        long id = create(c, key("decl"), "decline", 31);
        OrderDetailResponse d = orders.detail(id, staff);
        assertEquals("PAYMENT_FAILED", d.status());
        assertEquals("COMPENSATED", d.saga().state());
        assertTrue(d.saga().steps().containsAll(List.of("PAYMENT_DECLINED", "STOCK_RELEASED")));
        assertEquals(List.of("PENDING", "STOCK_RESERVED", "PAYMENT_PENDING", "COMPENSATION_PENDING", "PAYMENT_FAILED"), d.history().stream().map(h -> h.toStatus()).toList());
    }

    @Test
    void unknownPaymentIsReconciledNeverRefused() throws Exception {
        long c = customer("75004");
        UUID paymentId = UUID.randomUUID();
        when(payment.pay(anyLong(), anyLong(), anyString(), anyString(), anyBoolean(), any(), any())).thenThrow(new TransientFailure("délai dépassé"));
        long id = create(c, key("unk"), null, 41);
        assertEquals("PAYMENT_PENDING", status(id));
        var saga = orders.detail(id, staff).saga();
        assertEquals("PAYMENT_UNKNOWN", saga.state());
        assertEquals("RECONCILE_PAYMENT", saga.nextAction());
        assertEquals(1, saga.attempts());
        // l'échéance de reprise est dans le futur : le réconciliateur ne la voit pas encore ; on la rend échue puis un seul exécutant obtient le bail
        when(payment.paymentByOrder(id)).thenReturn(new DownstreamResponse(200, Map.of("status", "SUCCEEDED", "id", paymentId.toString())));
        jdbc.update("UPDATE saga_instances SET next_action_at = now() - interval '1 second' WHERE order_id = ?", id);
        assertTrue(sagas.findDueOrderIds(PageRequest.of(0, 50)).contains(id));
        assertEquals(1, sagas.lease(id));
        assertEquals(0, sagas.lease(id), "le bail est déjà pris : un seul exécutant reprend la saga");
        orders.paymentCheck(id, staff);
        OrderDetailResponse d = orders.detail(id, staff);
        assertEquals("PAID", d.status());
        assertEquals("COMPLETED", d.saga().state());
        assertEquals(paymentId, d.saga().paymentId());
    }

    @Test
    void paidOrderCanBeCancelledOnceWithItsRefundAndStockRelease() throws Exception {
        long c = customer("75005");
        long id = paidOrder(c, 51);
        assertEquals("VALIDATION_ERROR", assertThrows(ApiException.class, () -> orders.cancel(id, new CancelOrderRequest("OTHER", " "), staff)).code());
        OrderDetailResponse d = orders.cancel(id, new CancelOrderRequest("CHANGED_MIND", null), staff);
        assertEquals("CANCELLED", d.status());
        assertEquals("CANCELLED", d.saga().state());
        assertTrue(d.saga().steps().containsAll(List.of("CANCEL_REQUESTED", "PAYMENT_REFUNDED", "STOCK_RELEASED")));
        assertEquals("CANCELLED", d.shipment().status());
        assertEquals("CHANGED_MIND", d.shipment().cancelReasonCode());
        assertFalse(d.shipment().canCancel());
        assertEquals(List.of("PENDING", "STOCK_RESERVED", "PAYMENT_PENDING", "PAID", "CANCELLING", "CANCELLED"), d.history().stream().map(h -> h.toStatus()).toList());
        assertEquals(1, count("SELECT count(*) FROM outbox_events WHERE event_type = 'order.cancelled' AND aggregate_id = ?", String.valueOf(id)));
        assertEquals(1, count("SELECT count(*) FROM shipment_events e JOIN shipments s ON s.id = e.shipment_id WHERE s.order_id = ? AND e.event_type = 'CANCELLED'", id));
        // rejeu : l'état déjà atteint est renvoyé, rien n'est remboursé deux fois
        assertEquals("CANCELLED", orders.cancel(id, new CancelOrderRequest("CHANGED_MIND", null), staff).status());
        verify(payment, times(1)).refund(any(), anyString(), anyString());
        // une commande déjà expédiée ne s'annule plus
        long shipped = paidOrder(c, 52);
        orders.transition(shipped, "PREPARING", staff);
        orders.transition(shipped, "SHIPPED", staff);
        assertEquals("NOT_CANCELLABLE", assertThrows(ApiException.class, () -> orders.cancel(shipped, new CancelOrderRequest("CHANGED_MIND", null), staff)).code());
    }

    @Test
    void logisticsTransitionsFollowTheStateMachine() throws Exception {
        long c = customer("75006");
        long id = paidOrder(c, 61);
        assertEquals("INVALID_TRANSITION", assertThrows(ApiException.class, () -> orders.transition(id, "SHIPPED", staff)).code());
        assertEquals("VALIDATION_ERROR", assertThrows(ApiException.class, () -> orders.transition(id, "CANCELLED", staff)).code());
        assertEquals("PREPARING", orders.transition(id, "PREPARING", staff).status());
        assertEquals("PREPARING", orders.transition(id, "PREPARING", staff).status());      // rejeu
        assertEquals("SHIPPED", orders.transition(id, "SHIPPED", staff).status());
        assertEquals("PICKED_UP", orders.detail(id, staff).shipment().status());
        assertEquals("DELIVERED", orders.transition(id, "DELIVERED", staff).status());
        assertEquals(List.of("PICKED_UP", "DELIVERED"), jdbc.queryForList("SELECT e.event_type FROM shipment_events e JOIN shipments s ON s.id = e.shipment_id WHERE s.order_id = ? ORDER BY e.id", String.class, id));
        assertEquals("DELIVERED", orders.detail(id, staff).shipment().status());
        when(inventory.consume(any())).thenReturn(new DownstreamResponse(409, Map.of("code", "RESERVATION_NOT_CONFIRMED")));
        long other = paidOrder(c, 62);
        orders.transition(other, "PREPARING", staff);
        assertEquals("SHIPMENT_REFUSED", assertThrows(ApiException.class, () -> orders.transition(other, "SHIPPED", staff)).code());
        assertEquals("PREPARING", status(other));
    }

    // ---- droits d'objet, pages -----------------------------------------------------------------------------------------
    @Test
    void customersOnlySeeTheirOwnOrdersAndListsArePaginatedAndSorted() throws Exception {
        long c1 = customer("75007");
        long c2 = customer("75008");
        jdbc.update("UPDATE customers SET auth_issuer = 'http://issuer', auth_subject = ? WHERE id = ?", "sub-c1-" + c1, c1);
        Jwt client1 = jwt("sub-c1-" + c1, "customer");
        long mine = paidOrder(c1, 71);
        long theirs = paidOrder(c2, 72);
        assertEquals(c1, orders.linkedCustomerId(client1).orElseThrow());
        assertEquals(mine, orders.detail(mine, client1).id());
        assertEquals("NOT_FOUND", assertThrows(ApiException.class, () -> orders.detail(theirs, client1)).code());
        assertEquals("NOT_FOUND", assertThrows(ApiException.class, () -> orders.cancel(theirs, new CancelOrderRequest("CHANGED_MIND", null), client1)).code());
        var mineOnly = orders.list(client1, null, null, null, null, 1, 10);
        assertEquals(1, mineOnly.total());
        assertEquals(mine, mineOnly.items().get(0).id());
        assertNotNull(mineOnly.items().get(0).ticketNumber());
        assertEquals(0, orders.list(jwt("inconnu", "customer"), null, null, null, null, 1, 10).total());
        var all = orders.list(staff, "PAID", null, null, "total_asc", 1, 3);
        assertTrue(all.total() >= 2);
        assertTrue(all.items().size() <= 3);
        assertTrue(all.items().stream().allMatch(o -> o.status().equals("PAID")));
        for (int i = 1; i < all.items().size(); i++) assertTrue(all.items().get(i).totalCents() >= all.items().get(i - 1).totalCents());
        assertEquals("VALIDATION_ERROR", assertThrows(ApiException.class, () -> orders.list(staff, null, null, null, "n'importe quoi", 1, 10)).code());
        assertEquals(1, orders.list(staff, null, OffsetDateTime.now().minusDays(1), OffsetDateTime.now().plusDays(1), "created_asc", 1, 1000).items().stream().filter(o -> o.id() == mine).count());
        assertEquals("CUSTOMER_NOT_LINKED", assertThrows(ApiException.class, () -> orders.create(order(null, 71), key("nolink"), jwt("sans-client", "customer"), null)).code());
        assertEquals("FORBIDDEN", assertThrows(ApiException.class, () -> orders.create(order(c2, 71), key("other"), client1, null)).code());
    }

    // ---- livraison -------------------------------------------------------------------------------------------------------
    @Test
    void deliveryRunsFromReadyToDeliveredAndEveryActionIsReplayable() throws Exception {
        long c = customer("75010");
        String company = customers.get(c).companyName();
        long n = SEQ.incrementAndGet();
        String courierSub = "courier-" + n;
        Jwt courier = jwt(courierSub, "courier");
        Jwt logistics = jwt("log-" + n, "logistics");
        var created = deliveries.createCourier(new CreateCourierRequest("Livreur " + n, "0600000000", List.of("75", "92"), 2, courierSub), staff);
        assertTrue(created.identityLinked());
        assertEquals(0, created.load());
        assertEquals(List.of("75", "92"), created.zones());
        assertEquals("COURIER_IDENTITY_TAKEN", assertThrows(ApiException.class, () -> deliveries.createCourier(new CreateCourierRequest("Autre", null, List.of("75"), null, courierSub), staff)).code());
        assertFalse(deliveries.meView(courier).available());
        assertTrue(deliveries.setAvailability(courier, true).available());
        assertTrue(deliveries.courierList().stream().anyMatch(x -> x.id() == created.id() && x.available()));

        long id = paidOrder(c, 81);
        orders.transition(id, "PREPARING", staff);
        long shipment = jdbc.queryForObject("SELECT id FROM shipments WHERE order_id = ?", Long.class, id);
        var ready = deliveries.markReady(shipment, logistics, key("ready"));
        assertEquals("READY", ready.delivery().status());
        assertEquals("75", ready.delivery().zone());
        assertEquals(2, ready.delivery().totalQuantity());
        assertEquals("1 rue du Test, 75010 Paris, FR", ready.addressLine());
        String readyKey = jdbc.queryForObject("SELECT idem_key FROM shipment_events WHERE shipment_id = ? AND event_type = 'READY'", String.class, shipment);
        assertEquals("READY", deliveries.markReady(shipment, logistics, readyKey).delivery().status());          // rejeu (clé)
        assertEquals(1, count("SELECT count(*) FROM shipment_events WHERE shipment_id = ? AND event_type = 'READY'", shipment));
        var suggestion = deliveries.suggest(shipment);
        assertTrue(suggestion.ranking().stream().anyMatch(r -> r.courierId() == created.id()));
        var assigned = deliveries.assign(shipment, new AssignRequest(created.id(), null), logistics, null);
        assertEquals("ASSIGNED", assigned.delivery().status());
        assertEquals(created.id(), assigned.delivery().courierId());
        assertEquals("ASSIGNED", deliveries.assign(shipment, new AssignRequest(created.id(), null), logistics, null).delivery().status());   // rejeu : même affectation
        assertEquals(1, deliveries.courierList().stream().filter(x -> x.id() == created.id()).findFirst().orElseThrow().load());
        assertEquals("REASON_REQUIRED", assertThrows(ApiException.class, () -> deliveries.reassign(shipment, new AssignRequest(created.id() + 1, null), logistics, null)).code());

        // le livreur ne voit que ses missions
        var visible = deliveries.list(courier, null, null, false, null, 1, 10);
        assertEquals(1, visible.items().stream().filter(x -> x.id() == shipment).count());
        assertTrue(visible.items().stream().allMatch(x -> x.courierId() != null && x.courierId() == created.id()));
        assertTrue(visible.counters().isEmpty());
        assertEquals("COURIER_NOT_LINKED", assertThrows(ApiException.class, () -> deliveries.detail(shipment, jwt("autre-livreur-" + n, "courier"))).code());

        assertEquals("PICKED_UP", deliveries.pickup(shipment, courier, key("pick")).delivery().status());
        assertEquals("SHIPPED", status(id));
        assertEquals("PICKED_UP", deliveries.pickup(shipment, courier, null).delivery().status());             // rejeu
        assertEquals("IN_DELIVERY", deliveries.start(shipment, courier, null).delivery().status());
        var failed = deliveries.incident(shipment, new IncidentRequest("CUSTOMER_ABSENT", "personne"), courier, null);
        assertEquals("FAILED_ATTEMPT", failed.delivery().status());
        assertEquals(1, failed.delivery().attempts());
        assertEquals(1, failed.incidents().size());
        assertEquals("CUSTOMER_ABSENT", orders.detail(id, staff).shipment().events().stream().filter(e -> e.code().equals("FAILED_ATTEMPT")).findFirst().orElseThrow().detail());
        assertEquals("IN_DELIVERY", deliveries.start(shipment, courier, null).delivery().status());                                  // nouvelle tentative
        long item = jdbc.queryForObject("SELECT id FROM order_items WHERE order_id = ?", Long.class, id);
        assertEquals("PARTIAL_DELIVERY", assertThrows(ApiException.class, () -> deliveries.confirm(shipment, new ConfirmDeliveryRequest("M. Test", null,
                List.of(new ConfirmDeliveryRequest.Line(item, 1))), courier, null)).code());
        var done = deliveries.confirm(shipment, new ConfirmDeliveryRequest("M. Test", "reçu en main propre", null), courier, null);
        assertEquals("DELIVERED", done.delivery().status());
        assertEquals("DELIVERED", status(id));
        assertEquals("M. Test", jdbc.queryForObject("SELECT delivered_to FROM shipments WHERE id = ?", String.class, shipment));
        assertEquals(2, count("SELECT delivered_quantity FROM shipment_lines WHERE shipment_id = ?", shipment));
        assertEquals("DELIVERED", deliveries.confirm(shipment, null, courier, null).delivery().status());                           // rejeu
        assertEquals(List.of("READY", "ASSIGNED", "PICKED_UP", "IN_DELIVERY", "FAILED_ATTEMPT", "RETRY", "DELIVERED"), done.events().stream().map(e -> e.type()).toList());
        assertEquals(0, deliveries.courierList().stream().filter(x -> x.id() == created.id()).findFirst().orElseThrow().load());

        var list = deliveries.list(staff, "DELIVERED", null, false, company, 1, 5);
        assertEquals(1, list.items().size());
        assertEquals(shipment, list.items().get(0).id());
        assertEquals(deliveries.detail(shipment, staff).delivery().totalQuantity(), list.items().get(0).totalQuantity());
        assertEquals(deliveries.detail(shipment, staff).delivery().courierName(), list.items().get(0).courierName());
        assertEquals(deliveries.detail(shipment, staff).delivery().zone(), list.items().get(0).zone());
        assertEquals(DeliveryStateMachine.STATES, list.counters().keySet().stream().toList());
        assertTrue(list.counters().get("DELIVERED") >= 1);
        assertEquals("VALIDATION_ERROR", assertThrows(ApiException.class, () -> deliveries.list(staff, "INCONNU", null, false, null, 1, 5)).code());
        assertTrue(deliveries.list(staff, null, null, true, null, 1, 50).items().stream().noneMatch(x -> x.courierId() != null));
        assertEquals(1, deliveries.list(staff, null, null, false, String.valueOf(id), 1, 5).items().stream().filter(x -> x.orderId() == id).count());

        assertFalse(deliveries.setActive(created.id(), false).active());
        assertFalse(deliveries.courierList().stream().filter(x -> x.id() == created.id()).findFirst().orElseThrow().available());
        assertEquals("COURIER_INACTIVE", assertThrows(ApiException.class, () -> deliveries.meView(courier)).code());
        assertEquals("NOT_FOUND", assertThrows(ApiException.class, () -> deliveries.setActive(987_654_321L, true)).code());
    }

    @Test
    void assignmentRespectsCapacityZoneAndNeedsAReasonOutsideOfThem() throws Exception {
        long c = customer("75011");
        long n = SEQ.incrementAndGet();
        Jwt logistics = jwt("log-" + n, "logistics");
        var near = deliveries.createCourier(new CreateCourierRequest("Proche " + n, null, List.of("75"), 1, null), staff);
        var far = deliveries.createCourier(new CreateCourierRequest("Loin " + n, null, List.of("13"), 5, null), staff);
        long s1 = ready(paidOrder(c, 91), logistics);
        long s2 = ready(paidOrder(c, 92), logistics);
        assertEquals("REASON_REQUIRED", assertThrows(ApiException.class, () -> deliveries.assign(s1, new AssignRequest(near.id(), null), logistics, null)).code());   // livreur non disponible
        var ok = deliveries.assign(s1, new AssignRequest(near.id(), "dépannage"), logistics, null);
        assertEquals("ASSIGNED", ok.delivery().status());
        assertEquals("dépannage", ok.events().get(ok.events().size() - 1).reason());
        assertEquals("COURIER_AT_CAPACITY", assertThrows(ApiException.class, () -> deliveries.assign(s2, new AssignRequest(near.id(), "encore"), logistics, null)).code());
        assertEquals("REASON_REQUIRED", assertThrows(ApiException.class, () -> deliveries.assign(s2, new AssignRequest(far.id(), null), logistics, null)).code());   // hors zone
        var re = deliveries.reassign(s1, new AssignRequest(far.id(), "hors zone assumé"), logistics, null);
        assertEquals(far.id(), re.delivery().courierId());
        var back = deliveries.unassign(s1, "retour au pool", logistics, null);
        assertEquals("READY", back.delivery().status());
        assertNull(back.delivery().courierId());
        deliveries.assign(s2, new AssignRequest(far.id(), "ok"), logistics, null);
        assertEquals("ALREADY_ASSIGNED", assertThrows(ApiException.class, () -> deliveries.assign(s2, new AssignRequest(near.id(), "ok"), logistics, null)).code());
    }

    // ---- offres, panier --------------------------------------------------------------------------------------------------
    @Test
    void publishedOffersDiscountTheBasketAndPublishingReplacesThePreviousSet() throws Exception {
        int trigger = (int) SEQ.incrementAndGet();
        int offered = (int) SEQ.incrementAndGet();
        offers.publish(new PublishOffersRequest("v-" + trigger, List.of(new OfferRequest(trigger, offered, 10, 0.9))), "admin-sub");
        assertEquals(1, offers.activeFor(List.of(trigger)).size());
        var quote = offers.quote(List.of(trigger + ":1", offered + ":1"), staff);
        assertEquals(20_000, quote.listTotalCents());
        assertEquals(19_000, quote.totalCents());
        assertEquals(1_000, quote.discountCents());
        long c = customer("75012");
        long id = create(c, key("offer"), null, trigger, offered);
        var d = orders.detail(id, staff);
        assertEquals(38_000, d.totalCents());                     // 2 × 100,00 + 2 × 90,00
        var line = d.items().stream().filter(i -> i.productId() == offered).findFirst().orElseThrow();
        assertEquals(10, line.discountPercent());
        assertEquals(10_000, line.listUnitPriceCents());
        // une nouvelle publication désactive l'ancienne ; la même publication, rejouée, réactive sans doublon
        offers.publish(new PublishOffersRequest("v2-" + trigger, List.of()), "admin-sub");
        assertEquals(0, offers.activeFor(List.of(trigger)).size());
        offers.publish(new PublishOffersRequest("v3-" + trigger, List.of(new OfferRequest(trigger, offered, 15, 0.8))), "admin-sub");
        offers.publish(new PublishOffersRequest("v3-" + trigger, List.of(new OfferRequest(trigger, offered, 15, 0.8))), "admin-sub");
        assertEquals(15, offers.activeFor(List.of(trigger)).get(0).discountPercent());
        assertEquals(1, count("SELECT count(*) FROM cross_sell_offers WHERE trigger_product_id = ? AND offered_product_id = ?", trigger, offered));
        assertEquals("VALIDATION_ERROR", assertThrows(ApiException.class, () -> offers.publish(new PublishOffersRequest("x", List.of(new OfferRequest(5, 5, 10, 0.1))), "a")).code());
    }

    @Test
    void cartActivityWritesOneEventPerKey() {
        long c = customer("75013");
        jdbc.update("UPDATE customers SET auth_issuer = 'http://issuer', auth_subject = ? WHERE id = ?", "cart-sub-" + c, c);
        Jwt client = jwt("cart-sub-" + c, "customer");
        CartActivityRequest in = new CartActivityRequest(List.of(new OrderLineRequest(5, 2), new OrderLineRequest(6, 3)));
        String key = key("cart");
        assertEquals(202, carts.record(in, key, client).getStatusCode().value());
        assertEquals(200, carts.record(in, key, client).getStatusCode().value());
        assertEquals(1, count("SELECT count(*) FROM outbox_events WHERE event_type = 'cart.updated' AND aggregate_id = ?", "cart:" + c));
        assertEquals("CUSTOMER_NOT_LINKED", assertThrows(ApiException.class, () -> carts.record(in, key("other"), jwt("sans-client", "customer"))).code());
    }

    /**
     * La fenêtre « achat récent » (30 jours) se mesure sur l'horloge de la BASE, comme created_at : une commande payée il y a 30 jours moins une minute remise,
     * il y a 30 jours plus une minute ne remise plus. Les dates sont fabriquées par la base (now() ± intervalle), aucune horloge applicative n'intervient.
     */
    @Test
    void recentPurchaseWindowIsMeasuredOnTheDatabaseClock() throws Exception {
        int trigger = (int) SEQ.incrementAndGet();
        int offered = (int) SEQ.incrementAndGet();      // prix catalogue égaux : l'article principal est le plus petit identifiant
        offers.publish(new PublishOffersRequest("win-" + trigger, List.of(new OfferRequest(trigger, offered, 10, 0.9))), "admin-sub");
        long c = customer("75014");
        jdbc.update("UPDATE customers SET auth_issuer = 'http://issuer', auth_subject = ? WHERE id = ?", "win-sub-" + c, c);
        Jwt client = jwt("win-sub-" + c, "customer");
        long id = create(c, key("win"), null, trigger);                      // 2 × principal, payé maintenant
        assertEquals("PAID", status(id));
        assertEquals(10, offers.quote(List.of(offered + ":1"), client).lines().get(0).discountPercent());
        jdbc.update("UPDATE orders SET created_at = now() - interval '30 days' + interval '1 minute' WHERE id = ?", id);
        assertEquals(10, offers.quote(List.of(offered + ":1"), client).lines().get(0).discountPercent(), "encore dans la fenêtre de 30 jours");
        jdbc.update("UPDATE orders SET created_at = now() - interval '30 days' - interval '1 minute' WHERE id = ?", id);
        assertEquals(0, offers.quote(List.of(offered + ":1"), client).lines().get(0).discountPercent(), "hors de la fenêtre de 30 jours");
    }

    /** Deux affectations SIMULTANÉES sur un livreur de capacité 1 : le verrou du livreur les sérialise, une seule réussit, l'autre reçoit COURIER_AT_CAPACITY. */
    @Test
    void twoSimultaneousAssignmentsOnACourierOfCapacityOneHaveExactlyOneWinner() throws Exception {
        long c = customer("75015");
        long n = SEQ.incrementAndGet();
        Jwt logistics = jwt("log-" + n, "logistics");
        Jwt courier = jwt("courier-" + n, "courier");
        var created = deliveries.createCourier(new CreateCourierRequest("Unique " + n, null, List.of("75"), 1, "courier-" + n), staff);
        deliveries.setAvailability(courier, true);
        long s1 = ready(paidOrder(c, 95), logistics);
        long s2 = ready(paidOrder(c, 96), logistics);
        java.util.concurrent.ExecutorService pool = java.util.concurrent.Executors.newFixedThreadPool(2);
        java.util.concurrent.CountDownLatch start = new java.util.concurrent.CountDownLatch(1);
        List<java.util.concurrent.Future<String>> results = new java.util.ArrayList<>();
        for (long shipment : new long[] {s1, s2}) {
            results.add(pool.submit(() -> {
                start.await();
                try {
                    deliveries.assign(shipment, new AssignRequest(created.id(), null), logistics, null);
                    return "OK";
                } catch (ApiException e) {
                    return e.code();
                }
            }));
        }
        start.countDown();
        List<String> outcomes = List.of(results.get(0).get(), results.get(1).get());
        pool.shutdown();
        assertEquals(1, outcomes.stream().filter("OK"::equals).count(), outcomes.toString());
        assertEquals(1, outcomes.stream().filter("COURIER_AT_CAPACITY"::equals).count(), outcomes.toString());
        assertEquals(1, count("SELECT count(*) FROM shipments WHERE courier_id = ? AND status = 'ASSIGNED'", created.id()));
    }
}
