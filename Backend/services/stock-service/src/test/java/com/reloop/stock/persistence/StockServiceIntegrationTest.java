package com.reloop.stock.persistence;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicLong;

import com.reloop.common.exception.ApiException;
import com.reloop.stock.StockApplication;
import com.reloop.stock.dto.CreateUnitRequest;
import com.reloop.stock.dto.QualityCheckRequest;
import com.reloop.stock.dto.ReceiptRequest;
import com.reloop.stock.dto.ReservationLineRequest;
import com.reloop.stock.dto.ReservationResponse;
import com.reloop.stock.dto.ReserveRequest;
import com.reloop.stock.dto.StockAdjustmentRequest;
import com.reloop.stock.dto.StockLineResponse;
import com.reloop.stock.dto.UnitDetailResponse;
import com.reloop.stock.dto.UnitInstallRequest;
import com.reloop.stock.dto.UnitReserveRequest;
import com.reloop.stock.dto.UnitResponse;
import com.reloop.stock.service.InventoryService;
import com.reloop.stock.service.UnitService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/**
 * stock-service au complet (contexte Spring réel, mappage VALIDÉ contre le schéma Flyway réel, rôle inventory_svc) : réception et capacité, réservation atomique
 * (jamais au-delà du disponible, jamais deux réservations retenues pour une commande, concurrence), confirmation / libération / consommation applicables UNE fois,
 * balayeur d'expiration, mouvements et événements d'outbox, exemplaires traçables (contrôle qualité, réservation pour réparation, libération par déclencheur SQL,
 * installation), pagination, flux des mouvements.
 */
@SpringBootTest(classes = StockApplication.class, properties = {"spring.jpa.hibernate.ddl-auto=validate", "reloop.grpc.port=0", "reloop.reservation.sweep-delay-ms=3600000"})
@EnabledIfEnvironmentVariable(named = SandboxDatabase.URL_VARIABLE, matches = ".+")
class StockServiceIntegrationTest {
    @DynamicPropertySource
    static void database(DynamicPropertyRegistry registry) {
        SandboxDatabase.register(registry);
    }

    @Autowired InventoryService inventory;
    @Autowired UnitService units;
    @Autowired JdbcTemplate jdbc;

    private static final AtomicLong SEQ = new AtomicLong(1000 + (System.nanoTime() % 100_000L) * 10);

    @BeforeEach
    void clean() {
        jdbc.update("DELETE FROM outbox_events");
        jdbc.update("DELETE FROM idempotency_keys");
    }

    private long warehouse(int capacity) {
        return jdbc.queryForObject("INSERT INTO warehouses (code, name, location, capacity_units) VALUES (?, 'Entrepôt de test', 'Paris', ?) RETURNING id", Long.class,
                "T" + SEQ.incrementAndGet(), capacity);
    }

    private static int product() {
        return (int) SEQ.incrementAndGet();
    }

    private static long order() {
        return SEQ.incrementAndGet();
    }

    private StockLineResponse stockOf(int product, long warehouse, int quantity) {
        return inventory.receive(new ReceiptRequest(product, warehouse, quantity, "test"));
    }

    private ReserveRequest reserve(long order, int product, int qty) {
        return new ReserveRequest(order, List.of(new ReservationLineRequest(product, qty)));
    }

    private int events(String type) {
        return jdbc.queryForObject("SELECT count(*) FROM outbox_events WHERE event_type = ?", Integer.class, type);
    }

    private int count(String sql, Object... args) {
        return jdbc.queryForObject(sql, Integer.class, args);
    }

    // ---- réception, ajustement, capacité -------------------------------------------------------------------------
    @Test
    void receiptCreatesTheLineWritesAMovementAndAnEventWithTheWarehouseState() {
        long w = warehouse(100);
        int p = product();
        StockLineResponse line = stockOf(p, w, 10);
        assertEquals(10, line.quantityOnHand());
        assertEquals(0, line.quantityReserved());
        assertEquals(10, line.quantityAvailable());
        stockOf(p, w, 5);   // la ligne existe : la quantité s'ajoute
        assertEquals(15, inventory.stockLine(p, w).quantityOnHand());
        assertEquals(2, count("SELECT count(*) FROM stock_movements WHERE product_id = ? AND movement_type = 'RECEIPT'", p));
        var event = jdbc.queryForMap("SELECT payload->>'warehouse_capacity_units' AS cap, payload->>'warehouse_used_units' AS used FROM outbox_events "
                + "WHERE event_type = 'stock.movement' AND payload->>'product_id' = ? ORDER BY occurred_at DESC, event_id LIMIT 1", String.valueOf(p));
        assertEquals("100", event.get("cap"));
        assertEquals("15", event.get("used"));
        var occupancy = inventory.warehouses().stream().filter(x -> x.id() == w).findFirst().orElseThrow();
        assertEquals(15, occupancy.usedUnits());
        assertEquals(15.0, occupancy.fillRatePct());
    }

    @Test
    void receiptBeyondTheCapacityIsRefusedAndLeavesNothingBehind() {
        long w = warehouse(10);
        int p = product();
        ApiException e = assertThrows(ApiException.class, () -> stockOf(p, w, 11));
        assertEquals("CAPACITY_EXCEEDED", e.code());
        assertEquals(409, e.status());
        assertEquals(0, count("SELECT count(*) FROM stock WHERE product_id = ?", p));
        assertEquals("UNKNOWN_WAREHOUSE", assertThrows(ApiException.class, () -> stockOf(p, 987_654_321L, 1)).code());
    }

    @Test
    void adjustmentChangesTheThresholdAndTheQuantityWithTheirChecks() {
        long w = warehouse(100);
        int p = product();
        stockOf(p, w, 10);
        StockLineResponse a = inventory.adjust(p, new StockAdjustmentRequest(w, 7, -2, "casse"));
        assertEquals(8, a.quantityOnHand());
        assertEquals(7, a.reorderThreshold());
        assertFalse(a.isLow(), "disponible 8 > seuil 7 : le stock n'est pas bas");
    }

    @Test
    void adjustmentBelowReservedOrOnAnUnknownLineIsRefused() {
        long w = warehouse(100);
        int p = product();
        stockOf(p, w, 10);
        inventory.reserve(reserve(order(), p, 6), "adj-1");
        assertEquals("INVALID_ADJUSTMENT", assertThrows(ApiException.class, () -> inventory.adjust(p, new StockAdjustmentRequest(w, null, -5, "x"))).code());
        assertEquals(10, inventory.stockLine(p, w).quantityOnHand());
        assertEquals("NOT_FOUND", assertThrows(ApiException.class, () -> inventory.adjust(product(), new StockAdjustmentRequest(w, null, 1, "x"))).code());
    }

    // ---- réservation ---------------------------------------------------------------------------------------------
    @Test
    void reservationNeverExceedsTheAvailableAndRollsBackEntirely() {
        long w = warehouse(100);
        int p = product();
        stockOf(p, w, 5);
        long o = order();
        ApiException e = assertThrows(ApiException.class, () -> inventory.reserve(reserve(o, p, 6), "r-big"));
        assertEquals("INSUFFICIENT_STOCK", e.code());
        assertEquals(0, count("SELECT count(*) FROM reservations WHERE order_id = ?", o));
        assertEquals(0, inventory.stockLine(p, w).quantityReserved());
        ReservationResponse r = inventory.reserve(reserve(o, p, 5), "r-ok");
        assertEquals("ACTIVE", r.status());
        assertEquals(o, r.orderId());
        assertEquals(1, r.items().size());
        assertEquals(5, r.items().get(0).quantity());
        assertEquals(0, inventory.stockLine(p, w).quantityAvailable());
        assertEquals(1, events("reservation.created"));
        assertEquals(1, count("SELECT count(*) FROM stock_movements WHERE reservation_id = ?::uuid AND movement_type = 'RESERVE' AND reserved_delta = 5", r.id().toString()));
        assertEquals("RESERVATION_EXISTS", assertThrows(ApiException.class, () -> inventory.reserve(reserve(o, p, 1), "r-again")).code());
        assertEquals("VALIDATION_ERROR", assertThrows(ApiException.class, () -> inventory.reserve(new ReserveRequest(order(), List.of(new ReservationLineRequest(p, 1), new ReservationLineRequest(p, 2))), "dup")).code());
    }

    @Test
    void reservationSpansWarehousesWhenOneIsNotEnough() {
        long w1 = warehouse(100);
        long w2 = warehouse(100);
        int p = product();
        stockOf(p, w1, 3);
        stockOf(p, w2, 4);
        ReservationResponse r = inventory.reserve(reserve(order(), p, 6), "span");
        assertEquals(2, r.items().size());
        assertEquals(6, r.items().stream().mapToInt(i -> i.quantity()).sum());
        assertEquals(1, inventory.availability(List.of(p)).get(0).quantityAvailable());
        assertEquals("LOW", inventory.availability(List.of(p)).get(0).status());
        assertEquals("OUT_OF_STOCK", inventory.availability(List.of(product())).get(0).status());
    }

    @Test
    void releaseGivesTheStockBackExactlyOnce() {
        long w = warehouse(100);
        int p = product();
        stockOf(p, w, 5);
        ReservationResponse r = inventory.reserve(reserve(order(), p, 4), "rel");
        ReservationResponse released = inventory.release(r.id(), "ORDER_CANCELLED");
        assertEquals("RELEASED", released.status());
        assertEquals(5, inventory.stockLine(p, w).quantityAvailable());
        int movements = count("SELECT count(*) FROM stock_movements WHERE reservation_id = ?::uuid", r.id().toString());
        ReservationResponse again = inventory.release(r.id(), "ORDER_CANCELLED");
        assertEquals("RELEASED", again.status());
        assertEquals(5, inventory.stockLine(p, w).quantityAvailable());
        assertEquals(movements, count("SELECT count(*) FROM stock_movements WHERE reservation_id = ?::uuid", r.id().toString()));
        assertEquals("RESERVATION_RELEASED", assertThrows(ApiException.class, () -> inventory.confirm(r.id())).code());
        assertEquals("RESERVATION_NOT_CONFIRMED", assertThrows(ApiException.class, () -> inventory.consume(r.id())).code());
        assertEquals("NOT_FOUND", assertThrows(ApiException.class, () -> inventory.release(UUID.randomUUID(), "x")).code());
    }

    @Test
    void confirmThenConsumeShipsTheStockOnce() {
        long w = warehouse(100);
        int p = product();
        stockOf(p, w, 5);
        ReservationResponse r = inventory.reserve(reserve(order(), p, 2), "ship");
        assertEquals("RESERVATION_NOT_CONFIRMED", assertThrows(ApiException.class, () -> inventory.consume(r.id())).code());
        assertEquals("CONFIRMED", inventory.confirm(r.id()).status());
        assertEquals("CONFIRMED", inventory.confirm(r.id()).status());          // rejeu
        assertEquals("CONSUMED", inventory.consume(r.id()).status());
        StockLineResponse after = inventory.stockLine(p, w);
        assertEquals(3, after.quantityOnHand());
        assertEquals(0, after.quantityReserved());
        assertEquals("CONSUMED", inventory.consume(r.id()).status());           // rejeu : rien de plus ne sort
        assertEquals(3, inventory.stockLine(p, w).quantityOnHand());
        assertEquals("RESERVATION_CONSUMED", assertThrows(ApiException.class, () -> inventory.release(r.id(), "x")).code());
        assertEquals(1, count("SELECT count(*) FROM stock_movements WHERE reservation_id = ?::uuid AND movement_type = 'CONSUME'", r.id().toString()));
    }

    @Test
    void dueReservationsExpireAndGiveTheirStockBackOnce() {
        long w = warehouse(100);
        int p = product();
        stockOf(p, w, 5);
        ReservationResponse r = inventory.reserve(reserve(order(), p, 3), "exp");
        jdbc.update("UPDATE reservations SET expires_at = now() - interval '1 minute' WHERE id = ?::uuid", r.id().toString());
        assertEquals("RESERVATION_EXPIRED", assertThrows(ApiException.class, () -> inventory.confirm(r.id())).code());
        assertTrue(inventory.expireDue() >= 1);
        assertEquals("EXPIRED", inventory.reservation(r.id()).status());
        assertEquals(5, inventory.stockLine(p, w).quantityAvailable());
        assertEquals(0, inventory.expireDue());
        assertEquals(5, inventory.stockLine(p, w).quantityAvailable());
        assertEquals(1, count("SELECT count(*) FROM stock_movements WHERE reservation_id = ?::uuid AND movement_type = 'RELEASE'", r.id().toString()));
    }

    /**
     * Huit commandes demandent chacune 3 unités d'une référence dont le disponible de départ est 10 (un seul entrepôt, réception de 10) : au plus 3 réussissent
     * (3 × 3 = 9 ≤ 10), les 5 autres sont refusées en INSUFFICIENT_STOCK. Stock final attendu : 10 en main, 9 réservés, 1 disponible. Un refus ne laisse AUCUN effet
     * partiel : ni réservation, ni ligne, ni mouvement RESERVE, ni événement d'outbox, ni quantité réservée ; les trois réussites en ont chacune exactement un.
     */
    @Test
    void concurrentReservationsNeverOversell() throws Exception {
        final int onHand = 10, perReservation = 3, callers = 8, expectedSuccesses = onHand / perReservation;
        long w = warehouse(100);
        int p = product();
        stockOf(p, w, onHand);
        ExecutorService pool = Executors.newFixedThreadPool(callers);
        CountDownLatch start = new CountDownLatch(1);
        List<Long> orderIds = new ArrayList<>();
        List<Future<String>> results = new ArrayList<>();
        for (int i = 0; i < callers; i++) {
            long o = order();
            orderIds.add(o);
            results.add(pool.submit(() -> {
                start.await();
                try {
                    inventory.reserve(reserve(o, p, perReservation), "c-" + o);
                    return "OK";
                } catch (ApiException e) {
                    return e.code();
                }
            }));
        }
        start.countDown();
        List<Long> accepted = new ArrayList<>();
        List<Long> refused = new ArrayList<>();
        for (int i = 0; i < callers; i++) {
            String r = results.get(i).get();
            if (r.equals("OK")) accepted.add(orderIds.get(i));
            else {
                assertEquals("INSUFFICIENT_STOCK", r);
                refused.add(orderIds.get(i));
            }
        }
        pool.shutdown();
        assertEquals(expectedSuccesses, accepted.size(), "10 unités / 3 par commande : exactement 3 réservations");
        assertEquals(callers - expectedSuccesses, refused.size());

        // stock final : 10 en main, 9 réservés, 1 disponible
        StockLineResponse line = inventory.stockLine(p, w);
        assertEquals(onHand, line.quantityOnHand());
        assertEquals(expectedSuccesses * perReservation, line.quantityReserved());
        assertEquals(onHand - expectedSuccesses * perReservation, line.quantityAvailable());
        assertEquals(9, count("SELECT quantity_reserved FROM stock WHERE product_id = ? AND warehouse_id = ?", p, w));

        // les trois réussies : une réservation ACTIVE, une ligne de 3, un mouvement RESERVE (+3 réservés), un événement reservation.created
        for (long o : accepted) {
            assertEquals(1, count("SELECT count(*) FROM reservations WHERE order_id = ? AND status = 'ACTIVE'", o));
            assertEquals(perReservation, count("SELECT sum(i.quantity) FROM reservation_items i JOIN reservations r ON r.id = i.reservation_id WHERE r.order_id = ?", o));
            assertEquals(1, count("SELECT count(*) FROM stock_movements WHERE reference = ? AND movement_type = 'RESERVE' AND reserved_delta = ? AND quantity_delta = 0", "order-" + o, perReservation));
            assertEquals(1, count("SELECT count(*) FROM outbox_events WHERE event_type = 'reservation.created' AND payload->>'order_id' = ?", String.valueOf(o)));
        }
        // les cinq refusées : AUCUNE trace (retour arrière complet)
        for (long o : refused) {
            assertEquals(0, count("SELECT count(*) FROM reservations WHERE order_id = ?", o), "réservation de la commande refusée " + o);
            assertEquals(0, count("SELECT count(*) FROM reservation_items i JOIN reservations r ON r.id = i.reservation_id WHERE r.order_id = ?", o));
            assertEquals(0, count("SELECT count(*) FROM stock_movements WHERE reference = ?", "order-" + o), "mouvement de la commande refusée " + o);
            assertEquals(0, count("SELECT count(*) FROM outbox_events WHERE payload->>'order_id' = ?", String.valueOf(o)), "événement de la commande refusée " + o);
        }
        // totaux : 3 lignes pour 9 unités, 4 mouvements (1 réception + 3 réservations), 4 événements de mouvement + 3 de réservation pour cette référence
        assertEquals(accepted.size(), count("SELECT count(*) FROM reservations r JOIN reservation_items i ON i.reservation_id = r.id WHERE i.product_id = ?", p));
        assertEquals(9, count("SELECT sum(i.quantity) FROM reservation_items i WHERE i.product_id = ?", p));
        assertEquals(1 + expectedSuccesses, count("SELECT count(*) FROM stock_movements WHERE product_id = ?", p));
        assertEquals(9, count("SELECT sum(reserved_delta) FROM stock_movements WHERE product_id = ?", p));
        assertEquals(onHand, count("SELECT sum(quantity_delta) FROM stock_movements WHERE product_id = ?", p));
        assertEquals(1 + expectedSuccesses, count("SELECT count(*) FROM outbox_events WHERE event_type = 'stock.movement' AND payload->>'product_id' = ?", String.valueOf(p)));
        assertEquals(expectedSuccesses, count("SELECT count(*) FROM outbox_events WHERE event_type = 'reservation.created' AND payload->'items'->0->>'product_id' = ?", String.valueOf(p)));
    }

    // ---- lectures paginées, flux ---------------------------------------------------------------------------------
    @Test
    void pagesFiltersAndStreamKeepTheirContract() {
        long w = warehouse(1000);
        int p1 = product();
        int p2 = product();
        stockOf(p1, w, 3);                       // 3 <= seuil par défaut (5) : stock bas
        stockOf(p2, w, 50);
        var all = inventory.stock(null, w, false, 1, 10);
        assertEquals(2, all.total());
        assertEquals(List.of(p1, p2).stream().sorted().toList(), all.items().stream().map(i -> i.productId()).toList());
        var low = inventory.stock(null, w, true, 1, 10);
        assertEquals(1, low.total());
        assertEquals(p1, low.items().get(0).productId());
        var firstPage = inventory.stock(null, w, false, 1, 1);
        assertEquals(1, firstPage.items().size());
        assertEquals(2, firstPage.total());
        var moves = inventory.movements(p2, null, 1, 5);
        assertEquals(1, moves.total());
        assertEquals("RECEIPT", moves.items().get(0).movementType());
        assertNotNull(moves.items().get(0).occurredAt());
        OffsetDateTime epoch = OffsetDateTime.of(1970, 1, 1, 0, 0, 0, 0, java.time.ZoneOffset.UTC);
        var chunk = inventory.movementsAfter(epoch, 0, OffsetDateTime.now().plusMinutes(1), null, 100000);
        assertTrue(chunk.stream().anyMatch(m -> m.productId() == p1));
        assertTrue(chunk.stream().noneMatch(m -> m.id() <= 0));
        var typed = inventory.movementsAfter(epoch, 0, OffsetDateTime.now().plusMinutes(1), "RESERVE", 100000);
        assertTrue(typed.stream().allMatch(m -> m.movementType().equals("RESERVE")));
        var sorted = chunk.stream().map(m -> m.occurredAt()).toList();
        for (int i = 1; i < sorted.size(); i++) assertFalse(sorted.get(i).isBefore(sorted.get(i - 1)));
        assertEquals(0, inventory.reservations(order(), null).size());
    }

    @Test
    void reservationListGroupsItsLinesInOneQuery() {
        long w = warehouse(100);
        int p = product();
        stockOf(p, w, 20);
        long o = order();
        ReservationResponse r = inventory.reserve(reserve(o, p, 2), "list");
        var list = inventory.reservations(o, "ACTIVE");
        assertEquals(1, list.size());
        assertEquals(r.id(), list.get(0).id());
        assertEquals(1, list.get(0).items().size());
        assertEquals(0, inventory.reservations(o, "RELEASED").size());
    }

    // ---- exemplaires traçables -----------------------------------------------------------------------------------
    private UnitResponse newUnit(int product, long warehouse, String serial) {
        return units.receive(new CreateUnitRequest(product, warehouse, serial, "test"), "tester");
    }

    private UnitDetailResponse certify(UUID id) {
        return units.qualityCheck(id, new QualityCheckRequest("VISUAL", "PASS", "A", Map.of("poids", 12), "ok"), "tester");
    }

    @Test
    void unitIsCertifiedIntoTheStockWithItsQualityHistory() {
        long w = warehouse(100);
        int p = product();
        String serial = "SN-" + SEQ.incrementAndGet();
        UnitResponse u = newUnit(p, w, "  " + serial + " ");
        assertEquals("PENDING_QC", u.status());
        assertEquals(serial, u.serialNumber());
        assertNotNull(u.receivedAt());
        assertEquals("SERIAL_EXISTS", assertThrows(ApiException.class, () -> newUnit(p, w, serial)).code());
        assertEquals("UNKNOWN_WAREHOUSE", assertThrows(ApiException.class, () -> newUnit(p, 987_654_321L, "SN-X" + SEQ.incrementAndGet())).code());
        UnitDetailResponse d = certify(u.id());
        assertEquals("IN_STOCK", d.status());
        assertEquals("A", d.grade());
        assertNotNull(d.certifiedAt());
        assertEquals(1, d.qualityChecks().size());
        assertNotNull(d.qualityChecks().get(0).checkedAt());
        assertEquals(12, ((Number) d.qualityChecks().get(0).measurements().get("poids")).intValue());
        assertEquals(List.of("RECEIVED", "QUALITY_CHECK"), d.history().stream().map(h -> h.eventType()).toList());
        assertNotNull(d.history().get(1).occurredAt());
        assertEquals("PENDING_QC", d.history().get(1).fromStatus());
        assertEquals("IN_STOCK", d.history().get(1).toStatus());
        assertEquals(1, inventory.stockLine(p, w).quantityOnHand());
        assertEquals(1, events("unit.received"));
        assertEquals(1, events("unit.quality_checked"));
        assertEquals(1, units.inStockByProduct(List.of(p, product())).get(p).size());
        assertEquals(1, units.units(p, w, "IN_STOCK", 1, 10).total());
        assertEquals("NOT_FOUND", assertThrows(ApiException.class, () -> units.unit(UUID.randomUUID())).code());
        assertEquals("VALIDATION_ERROR", assertThrows(ApiException.class, () -> units.qualityCheck(u.id(), new QualityCheckRequest("VISUAL", "PASS", null, null, null), "t")).code());
    }

    @Test
    void failedCheckOnAStockedUnitRejectsItAndTakesItOutOfTheStock() {
        long w = warehouse(100);
        int p = product();
        UnitResponse u = newUnit(p, w, "SN-" + SEQ.incrementAndGet());
        certify(u.id());
        assertEquals(1, inventory.stockLine(p, w).quantityOnHand());
        UnitDetailResponse d = units.qualityCheck(u.id(), new QualityCheckRequest("FUNCTIONAL", "FAIL", null, null, "défaut"), "tester");
        assertEquals("REJECTED", d.status());
        assertEquals(0, inventory.stockLine(p, w).quantityOnHand());
        assertEquals("UNIT_NOT_CHECKABLE", assertThrows(ApiException.class, () -> certify(u.id())).code());
    }

    @Test
    void unitReservationForARepairIsExclusiveReplayableAndReleasedByTheTrigger() {
        long w = warehouse(100);
        int p = product();
        UnitResponse u = newUnit(p, w, "SN-" + SEQ.incrementAndGet());
        certify(u.id());
        UUID repair = UUID.randomUUID();
        UnitResponse reserved = units.reserve(u.id(), new UnitReserveRequest(repair, 60), "k1", "svc");
        assertEquals("RESERVED", reserved.status());
        assertNotNull(reserved.reservationId());
        assertEquals(1, inventory.stockLine(p, w).quantityReserved());
        assertEquals(reserved.reservationId(), units.reserve(u.id(), new UnitReserveRequest(repair, 60), "k1", "svc").reservationId());   // rejeu
        assertEquals("UNIT_NOT_AVAILABLE", assertThrows(ApiException.class, () -> units.reserve(u.id(), new UnitReserveRequest(UUID.randomUUID(), 60), "k2", "svc")).code());
        assertEquals(repair, inventory.reservation(reserved.reservationId()).repairId());
        UnitResponse released = units.release(u.id(), "REPAIR_CANCELLED");
        assertEquals("IN_STOCK", released.status());
        assertNull(released.reservationId());
        assertEquals(0, inventory.stockLine(p, w).quantityReserved());
        assertEquals(1, events("unit.released"));          // écrit par le déclencheur SQL de la base
        assertEquals("IN_STOCK", units.release(u.id(), "REPAIR_CANCELLED").status());   // rejeu : aucun effet
        assertEquals(1, events("unit.released"));
    }

    @Test
    void installingAReservedUnitConsumesItsStock() {
        long w = warehouse(100);
        int p = product();
        UnitResponse u = newUnit(p, w, "SN-" + SEQ.incrementAndGet());
        certify(u.id());
        UUID repair = UUID.randomUUID();
        units.reserve(u.id(), new UnitReserveRequest(repair, 60), "i1", "svc");
        assertEquals("UNIT_NOT_RESERVED_FOR_REPAIR", assertThrows(ApiException.class, () -> units.install(u.id(), new UnitInstallRequest(UUID.randomUUID(), "Lave-linge X"), "t")).code());
        UnitResponse installed = units.install(u.id(), new UnitInstallRequest(repair, "Lave-linge X"), "tech");
        assertEquals("INSTALLED", installed.status());
        assertEquals("Lave-linge X", installed.installedOn());
        assertNotNull(installed.installedAt());
        StockLineResponse line = inventory.stockLine(p, w);
        assertEquals(0, line.quantityOnHand());
        assertEquals(0, line.quantityReserved());
        assertEquals("INSTALLED", units.install(u.id(), new UnitInstallRequest(repair, "Lave-linge X"), "tech").status());   // rejeu
        assertEquals(1, count("SELECT count(*) FROM stock_movements WHERE product_id = ? AND movement_type = 'CONSUME'", p));
        assertEquals(List.of("RECEIVED", "QUALITY_CHECK", "RESERVED", "INSTALLED"), units.detail(u.id()).history().stream().map(h -> h.eventType()).toList());
    }

    /**
     * certified_at et installed_at viennent de l'horloge de la BASE : dans la transaction du contrôle (ou de l'installation), ils sont exactement égaux à l'horodatage
     * que la base donne à l'évènement d'historique écrit dans la même transaction (DEFAULT now()). Une horloge applicative donnerait quelques microsecondes de plus,
     * et, avec plusieurs instances, un ordre de certification (utilisé par repairs-service pour départager des exemplaires de même grade) dépendant de leurs horloges.
     */
    @Test
    void certificationAndInstallationTimestampsComeFromTheDatabaseClock() {
        long w = warehouse(100);
        int p = product();
        UnitResponse u = newUnit(p, w, "SN-" + SEQ.incrementAndGet());
        certify(u.id());
        var cert = jdbc.queryForMap("SELECT u.certified_at, e.occurred_at FROM units u JOIN unit_events e ON e.unit_id = u.id AND e.event_type = 'QUALITY_CHECK' WHERE u.id = ?::uuid", u.id().toString());
        assertNotNull(cert.get("certified_at"));
        assertEquals(cert.get("occurred_at"), cert.get("certified_at"));
        UUID repair = UUID.randomUUID();
        units.reserve(u.id(), new UnitReserveRequest(repair, 60), "clk-" + SEQ.incrementAndGet(), "svc");
        units.install(u.id(), new UnitInstallRequest(repair, "Machine Y"), "tech");
        var inst = jdbc.queryForMap("SELECT u.installed_at, e.occurred_at FROM units u JOIN unit_events e ON e.unit_id = u.id AND e.event_type = 'INSTALLED' WHERE u.id = ?::uuid", u.id().toString());
        assertNotNull(inst.get("installed_at"));
        assertEquals(inst.get("occurred_at"), inst.get("installed_at"));
    }

    /** Deux réparations réservent EN MÊME TEMPS le même exemplaire : le verrou de l'exemplaire les sérialise, une seule gagne, l'autre reçoit UNIT_NOT_AVAILABLE. */
    @Test
    void twoRepairsReservingTheSameUnitAtOnceHaveExactlyOneWinner() throws Exception {
        long w = warehouse(100);
        int p = product();
        UnitResponse u = newUnit(p, w, "SN-" + SEQ.incrementAndGet());
        certify(u.id());
        ExecutorService pool = Executors.newFixedThreadPool(2);
        CountDownLatch start = new CountDownLatch(1);
        List<Future<String>> results = new ArrayList<>();
        for (int i = 0; i < 2; i++) {
            UUID repair = UUID.randomUUID();
            String key = "dup-" + SEQ.incrementAndGet();
            results.add(pool.submit(() -> {
                start.await();
                try {
                    units.reserve(u.id(), new UnitReserveRequest(repair, 60), key, "svc");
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
        assertEquals(1, outcomes.stream().filter("UNIT_NOT_AVAILABLE"::equals).count(), outcomes.toString());
        assertEquals(1, inventory.stockLine(p, w).quantityReserved());
        assertEquals(1, count("SELECT count(*) FROM reservations r JOIN reservation_items i ON i.reservation_id = r.id WHERE i.product_id = ?", p));
    }
}
