package com.reloop.common.persistence;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;
import java.util.UUID;

import com.reloop.common.event.OutboxWriter;
import com.reloop.common.exception.ApiException;
import com.reloop.common.service.IdempotencyService;
import com.reloop.common.service.IdempotencyService.Begin;
import com.reloop.common.service.IdempotencyService.Kind;
import com.reloop.common.service.IdempotencyService.Result;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Outbox et idempotence sur un VRAI PostgreSQL (schéma `payments` de la base jetable, rôle payments_svc) : mappage jsonb, insertion atomique
 * ON CONFLICT, rejeu, empreinte différente, purge, annulation de la clé quand l'opération échoue.
 */
@SpringBootTest(classes = CommonJpaApplication.class, properties = {"spring.jpa.hibernate.ddl-auto=validate", "spring.jpa.open-in-view=false"})
@EnabledIfEnvironmentVariable(named = SandboxDatabase.URL_VARIABLE, matches = ".+")
class OutboxAndIdempotencyIntegrationTest {
    @DynamicPropertySource
    static void database(DynamicPropertyRegistry registry) {
        SandboxDatabase.register(registry, "payments_svc");
    }

    @Autowired IdempotencyService idem;
    @Autowired OutboxWriter outbox;
    @Autowired JdbcTemplate jdbc;
    @Autowired TransactionTemplate tx;

    @BeforeEach
    void clean() {
        jdbc.update("DELETE FROM idempotency_keys");
    }

    @Test
    void outboxWritesAJsonbDocumentInTheCallersTransaction() {
        String aggregate = "t-" + UUID.randomUUID();
        tx.executeWithoutResult(st -> outbox.write("payment.succeeded", "payment", aggregate, Map.of("order_id", 7, "items", java.util.List.of(Map.of("q", 2)))));
        Map<String, Object> row = jdbc.queryForMap("SELECT event_type, schema_version, aggregate_type, correlation_id, jsonb_typeof(payload) AS kind, payload->>'order_id' AS order_id, "
                + "payload->'items'->0->>'q' AS qty, published_at, publish_attempts FROM outbox_events WHERE aggregate_id = ?", aggregate);
        assertEquals("payment.succeeded", row.get("event_type"));
        assertEquals(1, row.get("schema_version"));
        assertEquals("n/a", row.get("correlation_id"));
        assertEquals("object", row.get("kind"));      // un objet JSON, pas une chaîne JSON échappée
        assertEquals("7", row.get("order_id"));
        assertEquals("2", row.get("qty"));
        assertEquals(null, row.get("published_at"));
        assertEquals(0, row.get("publish_attempts"));
    }

    @Test
    void outboxRowDisappearsWithARolledBackTransaction() {
        String aggregate = "rb-" + UUID.randomUUID();
        assertThrows(IllegalStateException.class, () -> tx.executeWithoutResult(st -> {
            outbox.write("payment.declined", "payment", aggregate, Map.of("order_id", 1));
            throw new IllegalStateException("échec métier après l'écriture de l'événement");
        }));
        assertEquals(0, jdbc.queryForObject("SELECT count(*) FROM outbox_events WHERE aggregate_id = ?", Integer.class, aggregate));
    }

    @Test
    void sameKeySameBodyReplaysTheStoredAnswer() {
        Map<String, Object> body = Map.of("order_id", 1);
        assertEquals(Kind.NEW, tx.execute(st -> idem.begin("scope", "actor", "key-1", body)).kind());
        Begin again = tx.execute(st -> idem.begin("scope", "actor", "key-1", body));
        assertEquals(Kind.IN_PROGRESS, again.kind());
        tx.executeWithoutResult(st -> idem.complete("scope", "actor", "key-1", 201, Map.of("id", 42)));
        Begin replay = tx.execute(st -> idem.begin("scope", "actor", "key-1", body));
        assertEquals(Kind.REPLAY, replay.kind());
        assertEquals(201, replay.status());
        assertEquals("42", jdbc.queryForObject("SELECT response_body->>'id' FROM idempotency_keys WHERE idem_key = 'key-1'", String.class));
        assertTrue(replay.body().contains("\"id\""), replay.body());
        assertEquals("object", jdbc.queryForObject("SELECT jsonb_typeof(response_body) FROM idempotency_keys WHERE idem_key = 'key-1'", String.class));
    }

    @Test
    void sameKeyDifferentBodyIsRefused() {
        tx.execute(st -> idem.begin("scope", "actor", "key-2", Map.of("a", 1)));
        ApiException e = assertThrows(ApiException.class, () -> tx.execute(st -> idem.begin("scope", "actor", "key-2", Map.of("a", 2))));
        assertEquals(409, e.status());
        assertEquals("IDEMPOTENCY_KEY_REUSED", e.code());
    }

    @Test
    void checkpointKeepsTheKeyInProgressAndReleaseFreesIt() {
        tx.execute(st -> idem.begin("scope", "actor", "key-3", Map.of("a", 1)));
        tx.executeWithoutResult(st -> idem.checkpoint("scope", "actor", "key-3", Map.of("order_id", 9)));
        Begin b = tx.execute(st -> idem.begin("scope", "actor", "key-3", Map.of("a", 1)));
        assertEquals(Kind.IN_PROGRESS, b.kind());
        assertTrue(b.body().contains("order_id"), b.body());
        tx.executeWithoutResult(st -> idem.release("scope", "actor", "key-3"));
        assertEquals(Kind.NEW, tx.execute(st -> idem.begin("scope", "actor", "key-3", Map.of("a", 1))).kind());
    }

    @Test
    void executeRollsBackTheKeyWhenTheOperationFails() {
        assertThrows(ApiException.class, () -> idem.execute("scope", "actor", "key-4", Map.of("a", 1), () -> {
            throw new ApiException(409, "BUSINESS", "refus métier");
        }));
        assertEquals(0, jdbc.queryForObject("SELECT count(*) FROM idempotency_keys WHERE idem_key = 'key-4'", Integer.class));
        var ok = idem.execute("scope", "actor", "key-4", Map.of("a", 1), () -> new Result<>(201, Map.of("ok", true)));
        assertEquals(201, ok.getStatusCode().value());
        var replay = idem.execute("scope", "actor", "key-4", Map.of("a", 1), () -> new Result<>(201, Map.of("ok", false)));
        assertEquals(200, replay.getStatusCode().value());
        assertEquals("true", replay.getHeaders().getFirst("Idempotent-Replay"));
        assertTrue(replay.getBody().contains("true"));
    }

    @Test
    void expiredKeysDoNotCountAndArePurged() {
        tx.execute(st -> idem.begin("scope", "actor", "key-5", Map.of("a", 1)));
        jdbc.update("UPDATE idempotency_keys SET expires_at = now() - interval '1 hour'");
        assertEquals(Kind.NEW, tx.execute(st -> idem.begin("scope", "actor", "key-5", Map.of("a", 1))).kind());
        jdbc.update("UPDATE idempotency_keys SET expires_at = now() - interval '1 hour'");
        assertEquals(1, idem.purgeExpired());
        assertFalse(jdbc.queryForObject("SELECT count(*) FROM idempotency_keys", Integer.class) > 0);
    }
}
