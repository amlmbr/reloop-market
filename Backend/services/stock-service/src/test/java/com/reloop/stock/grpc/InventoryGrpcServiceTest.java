package com.reloop.stock.grpc;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import java.time.OffsetDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.IntStream;

import com.reloop.stock.dto.AvailabilityResponse;
import com.reloop.stock.dto.MovementResponse;
import com.reloop.stock.dto.UnitResponse;
import com.reloop.stock.service.InventoryService;
import com.reloop.stock.service.UnitService;
import io.grpc.ManagedChannel;
import io.grpc.Metadata;
import io.grpc.Server;
import io.grpc.ServerInterceptors;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.grpc.inprocess.InProcessChannelBuilder;
import io.grpc.inprocess.InProcessServerBuilder;
import io.grpc.stub.MetadataUtils;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import org.slf4j.LoggerFactory;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.oauth2.jwt.BadJwtException;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.security.oauth2.jwt.JwtException;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationConverter;

/**
 * Contrat gRPC sans réseau (serveur en mémoire) : droits par méthode, arguments invalides, forme des réponses. Le décodeur est simulé ici
 * (le jeton vaut le nom du rôle) ; la validation réelle du jeton Keycloak est prouvée par tests/integration/repairs/test_grpc_inventory.py.
 */
class InventoryGrpcServiceTest {
    private final InventoryService inventory = mock(InventoryService.class);
    private final UnitService units = mock(UnitService.class);
    private final SimpleMeterRegistry meters = new SimpleMeterRegistry();
    private Server server;
    private ManagedChannel channel;

    @BeforeEach
    void start() throws Exception {
        JwtDecoder decoder = token -> {
            if (token.equals("faux")) throw new BadJwtException("signature");
            if (token.equals("jwks-injoignable")) throw new JwtException("jwks");
            return Jwt.withTokenValue(token).header("alg", "RS256").subject("sub-" + token).claim("roles", List.of(token)).build();
        };
        JwtAuthenticationConverter converter = new JwtAuthenticationConverter();
        converter.setJwtGrantedAuthoritiesConverter(jwt -> jwt.getClaimAsStringList("roles").stream()
                .<GrantedAuthority>map(r -> new SimpleGrantedAuthority("ROLE_" + r)).toList());
        String name = InProcessServerBuilder.generateName();
        server = InProcessServerBuilder.forName(name).directExecutor()
                .addService(ServerInterceptors.intercept(new InventoryGrpcService(inventory, units),
                        new GrpcAuthInterceptor(decoder, converter, meters)))
                .build().start();
        channel = InProcessChannelBuilder.forName(name).directExecutor().build();
    }

    @AfterEach
    void stop() {
        channel.shutdownNow();
        server.shutdownNow();
    }

    private InventoryAvailabilityGrpc.InventoryAvailabilityBlockingStub stub(String token) {
        var stub = InventoryAvailabilityGrpc.newBlockingStub(channel);
        if (token == null) return stub;
        Metadata headers = new Metadata();
        headers.put(GrpcAuthInterceptor.AUTHORIZATION, "Bearer " + token);
        return stub.withInterceptors(MetadataUtils.newAttachHeadersInterceptor(headers));
    }

    private static BatchListCertifiedUnitsRequest unitsOf(Integer... ids) {
        return BatchListCertifiedUnitsRequest.newBuilder().addAllProductIds(Arrays.asList(ids)).build();
    }

    private static BatchGetAvailabilityRequest availabilityOf(Integer... ids) {
        return BatchGetAvailabilityRequest.newBuilder().addAllProductIds(Arrays.asList(ids)).build();
    }

    private static Status.Code code(Runnable call) {
        return assertThrows(StatusRuntimeException.class, call::run).getStatus().getCode();
    }

    @Test
    void refusesWithoutAValidTokenAndNeverReadsTheStock() {
        assertEquals(Status.Code.UNAUTHENTICATED, code(() -> stub(null).batchListCertifiedUnits(unitsOf(1))));
        assertEquals(Status.Code.UNAUTHENTICATED, code(() -> stub("faux").batchListCertifiedUnits(unitsOf(1))));
        assertEquals(Status.Code.UNAVAILABLE, code(() -> stub("jwks-injoignable").batchListCertifiedUnits(unitsOf(1))));
        assertEquals(Status.Code.PERMISSION_DENIED, code(() -> stub("customer").batchListCertifiedUnits(unitsOf(1))));
        assertEquals(Status.Code.PERMISSION_DENIED, code(() -> stub("visiteur").batchGetAvailability(availabilityOf(1))));
        assertEquals(Status.Code.PERMISSION_DENIED, code(() -> stub("sales").batchListCertifiedUnits(unitsOf(1))));
        verifyNoInteractions(inventory, units);
        assertEquals(2, meters.get("reloop.grpc.server.requests").tag("status", "UNAUTHENTICATED").timer().count());
    }

    @Test
    void rejectsAnEmptyTooLargeOrNonPositiveList() {
        Integer[] tooMany = IntStream.rangeClosed(1, 101).boxed().toArray(Integer[]::new);
        for (BatchListCertifiedUnitsRequest bad : List.of(unitsOf(), unitsOf(tooMany), unitsOf(1, 0))) {
            assertEquals(Status.Code.INVALID_ARGUMENT, code(() -> stub("service_account").batchListCertifiedUnits(bad)));
        }
        assertEquals(Status.Code.INVALID_ARGUMENT, code(() -> stub("sales").batchGetAvailability(availabilityOf())));
        verifyNoInteractions(inventory, units);
    }

    @Test
    void availabilityKeepsTheRequestedOrderAndStatus() {
        when(inventory.availability(List.of(7, 3))).thenReturn(List.of(new AvailabilityResponse(7, 9, "IN_STOCK"), new AvailabilityResponse(3, 0, "OUT_OF_STOCK")));
        var items = stub("sales").batchGetAvailability(availabilityOf(7, 3)).getItemsList();
        assertEquals(List.of(7, 3), items.stream().map(Availability::getProductId).toList());
        assertEquals(AvailabilityStatus.IN_STOCK, items.get(0).getStatus());
        assertEquals(9, items.get(0).getQuantityAvailable());
        assertEquals(AvailabilityStatus.OUT_OF_STOCK, items.get(1).getStatus());
    }

    @Test
    void unitsGiveOneEntryPerRequestedProductEvenWhenEmpty() {
        UUID id = UUID.randomUUID();
        UnitResponse unit = new UnitResponse(id, 5, 2, "SN-1", "IN_STOCK", "A", "RECOVERY", null, null,
                OffsetDateTime.parse("2026-12-01T08:00:00Z"), OffsetDateTime.parse("2026-12-02T09:30:00.250Z"), null);
        when(units.inStockByProduct(any())).thenReturn(Map.of(5, List.of(unit), 8, List.of()));
        var items = stub("service_account").batchListCertifiedUnits(unitsOf(8, 5)).getItemsList();
        assertEquals(List.of(8, 5), items.stream().map(ProductCertifiedUnits::getProductId).toList());
        assertEquals(0, items.get(0).getUnitsCount());
        CertifiedUnit got = items.get(1).getUnits(0);
        assertEquals(id.toString(), got.getId());
        assertEquals(2, got.getWarehouseId());
        assertEquals("SN-1", got.getSerialNumber());
        assertEquals("A", got.getGrade());
        assertEquals(OffsetDateTime.parse("2026-12-02T09:30:00.250Z").toEpochSecond(), got.getCertifiedAt().getSeconds());
        assertEquals(250_000_000, got.getCertifiedAt().getNanos());
    }

    private static MovementResponse movement(long id) {
        return new MovementResponse(id, 5, 2, "CONSUME", -1, 0, null, null, OffsetDateTime.parse("2026-12-01T08:00:00Z").plusSeconds(id));
    }

    @Test
    void theStreamSendsEveryChunkInOrderThenCompletes() {
        OffsetDateTime since = OffsetDateTime.parse("2026-11-01T00:00:00Z");
        List<MovementResponse> first = IntStream.rangeClosed(1, 200).mapToObj(i -> movement(i)).toList();
        when(inventory.movementsAfter(any(), anyLong(), any(), eq("CONSUME"), anyInt()))
                .thenReturn(first).thenReturn(List.of(movement(201))).thenReturn(List.of());
        var request = StreamStockMovementsRequest.newBuilder().setMovementType("CONSUME")
                .setSince(com.google.protobuf.Timestamp.newBuilder().setSeconds(since.toEpochSecond())).build();

        var received = new java.util.ArrayList<StockMovement>();
        stub("service_account").streamStockMovements(request).forEachRemaining(batch -> received.addAll(batch.getItemsList()));

        assertEquals(IntStream.rangeClosed(1, 201).mapToObj(Long::valueOf).toList(), received.stream().map(StockMovement::getId).toList());
        assertEquals(-1, received.get(0).getQuantityDelta());
        // le deuxième paquet part du curseur du dernier mouvement envoyé, pas d'un décalage
        verify(inventory).movementsAfter(eq(first.get(199).occurredAt()), eq(200L), any(), eq("CONSUME"), eq(InventoryGrpcService.STREAM_CHUNK));
        verify(inventory).movementsAfter(eq(since), eq(0L), any(), eq("CONSUME"), eq(InventoryGrpcService.STREAM_CHUNK));
    }

    @Test
    void theStreamIsRefusedToCustomersAndFailsLoudlyWhenTheDatabaseDoes() {
        var request = StreamStockMovementsRequest.getDefaultInstance();
        assertEquals(Status.Code.PERMISSION_DENIED, code(() -> stub("customer").streamStockMovements(request).hasNext()));
        assertEquals(Status.Code.PERMISSION_DENIED, code(() -> stub("sales").streamStockMovements(request).hasNext()));
        assertEquals(Status.Code.UNAUTHENTICATED, code(() -> stub(null).streamStockMovements(request).hasNext()));
        verifyNoInteractions(inventory);

        when(inventory.movementsAfter(any(), anyLong(), any(), any(), anyInt()))
                .thenReturn(List.of(movement(1))).thenThrow(new DataAccessResourceFailureException("base arrêtée"));
        var stream = stub("analyst").streamStockMovements(request);
        assertEquals(Status.Code.UNAVAILABLE, code(() -> stream.forEachRemaining(m -> { })));
    }

    // ---- traçabilité : un appel perdu, refusé ou lent laisse une ligne côté serveur, avec l'identifiant de corrélation du client ------------------------------
    private ListAppender<ILoggingEvent> captureInterceptorLog() {
        Logger logger = (Logger) LoggerFactory.getLogger(GrpcAuthInterceptor.class);
        ListAppender<ILoggingEvent> appender = new ListAppender<>();
        appender.start();
        logger.addAppender(appender);
        logger.setLevel(Level.WARN);
        return appender;
    }

    private InventoryAvailabilityGrpc.InventoryAvailabilityBlockingStub stubWithCorrelation(String token, String correlation) {
        Metadata headers = new Metadata();
        headers.put(GrpcAuthInterceptor.AUTHORIZATION, "Bearer " + token);
        headers.put(GrpcAuthInterceptor.CORRELATION, correlation);
        return InventoryAvailabilityGrpc.newBlockingStub(channel).withInterceptors(MetadataUtils.newAttachHeadersInterceptor(headers));
    }

    @Test
    void aFailedCallIsLoggedWithItsStatusMethodAndCorrelationIdButAFastSuccessIsNot() {
        ListAppender<ILoggingEvent> log = captureInterceptorLog();
        try {
            when(inventory.availability(List.of(7))).thenReturn(List.of(new AvailabilityResponse(7, 9, "IN_STOCK")));
            stubWithCorrelation("sales", "req-ok-1").batchGetAvailability(availabilityOf(7));
            assertEquals(0, log.list.stream().filter(e -> e.getFormattedMessage().contains("req-ok-1")).count(), "un appel rapide et réussi ne journalise rien");

            assertEquals(Status.Code.INVALID_ARGUMENT, code(() -> stubWithCorrelation("sales", "req-bad-2").batchGetAvailability(availabilityOf())));
            var line = log.list.stream().filter(e -> e.getFormattedMessage().contains("req-bad-2")).findFirst().orElseThrow().getFormattedMessage();
            org.junit.jupiter.api.Assertions.assertTrue(line.contains("INVALID_ARGUMENT") && line.contains("BatchGetAvailability") && line.contains("durée_ms="), line);
        } finally {
            ((Logger) LoggerFactory.getLogger(GrpcAuthInterceptor.class)).detachAppender(log);
        }
    }

    @Test
    void aSlowButSuccessfulCallIsLoggedBeforeItBecomesAClientTimeout() {
        ListAppender<ILoggingEvent> log = captureInterceptorLog();
        try {
            when(inventory.availability(List.of(7))).thenAnswer(invocation -> {
                Thread.sleep(GrpcAuthInterceptor.SLOW_MILLIS + 150);
                return List.of(new AvailabilityResponse(7, 9, "IN_STOCK"));
            });
            stubWithCorrelation("sales", "req-slow-3").batchGetAvailability(availabilityOf(7));
            var line = log.list.stream().filter(e -> e.getFormattedMessage().contains("req-slow-3")).findFirst().orElseThrow().getFormattedMessage();
            org.junit.jupiter.api.Assertions.assertTrue(line.contains("OK") && line.contains("durée_ms="), line);
        } finally {
            ((Logger) LoggerFactory.getLogger(GrpcAuthInterceptor.class)).detachAppender(log);
        }
    }
}
