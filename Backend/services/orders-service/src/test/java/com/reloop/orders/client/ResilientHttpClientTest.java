package com.reloop.orders.client;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.io.OutputStream;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

import com.reloop.orders.config.DownstreamProperties;
import com.reloop.orders.exception.TransientFailure;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import tools.jackson.databind.json.JsonMapper;

/**
 * Appels sortants : une écriture à clé d'idempotence est rejouée UNE fois quand la connexion est coupée avant toute réponse (connexion réutilisée que le serveur a fermée),
 * jamais après un délai dépassé (l'issue serait inconnue) ; chaque appel est compté par service et par issue. Serveur TCP local réel, pas de simulation du client.
 */
class ResilientHttpClientTest {
    private ServerSocket server;
    private final AtomicInteger accepted = new AtomicInteger();

    @AfterEach
    void stop() throws IOException { if (server != null) server.close(); }

    /** Serveur local : `behaviours[i]` décide de la i-ᵉ connexion ; « reset » ferme sans répondre, « slow » se tait, « ok » répond 200. */
    private int serve(String... behaviours) throws IOException {
        server = new ServerSocket(0);
        Thread t = new Thread(() -> {
            try {
                for (String behaviour : behaviours) {
                    Socket s = server.accept();
                    accepted.incrementAndGet();
                    byte[] buffer = new byte[4096];
                    s.getInputStream().read(buffer);
                    switch (behaviour) {
                        case "reset" -> s.close();
                        case "slow" -> { Thread.sleep(1500); s.close(); }
                        default -> {
                            byte[] body = "{\"ok\":true}".getBytes(StandardCharsets.UTF_8);
                            OutputStream out = s.getOutputStream();
                            out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: " + body.length + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.UTF_8));
                            out.write(body);
                            out.flush();
                            s.close();
                        }
                    }
                }
            } catch (Exception ignored) { /* arrêt du test */ }
        });
        t.setDaemon(true);
        t.start();
        return server.getLocalPort();
    }

    private ResilientHttpClient client(SimpleMeterRegistry meters) {
        return new ResilientHttpClient(JsonMapper.builder().build(), new DownstreamProperties("", "", "", "", "", "", 500, 400), meters);
    }

    @Test
    void a_write_with_an_idempotency_key_is_replayed_once_after_a_dropped_connection() throws Exception {
        int port = serve("reset", "ok");
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        DownstreamResponse r = client(meters).callIdempotent("payment", HttpMethod.POST, "http://127.0.0.1:" + port + "/v1/payments", Map.of("Idempotency-Key", "k1"), Map.of("a", 1));
        assertThat(r.status()).isEqualTo(200);
        assertThat(accepted.get()).isEqualTo(2);
        assertThat(meters.counter("reloop_downstream_calls_total", "caller", "orders-service", "target", "payment", "outcome", "ok").count()).isEqualTo(1.0);
    }

    @Test
    void a_timeout_is_never_replayed_the_result_stays_unknown() throws Exception {
        int port = serve("slow", "ok");
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        assertThatThrownBy(() -> client(meters).callIdempotent("payment", HttpMethod.POST, "http://127.0.0.1:" + port + "/v1/payments", Map.of("Idempotency-Key", "k2"), Map.of("a", 1)))
                .isInstanceOf(TransientFailure.class);
        assertThat(accepted.get()).as("une seule tentative : le service a pu agir").isEqualTo(1);
        assertThat(meters.counter("reloop_downstream_calls_total", "caller", "orders-service", "target", "payment", "outcome", "timeout").count()).isEqualTo(1.0);
    }

    @Test
    void a_dropped_connection_twice_fails_and_is_counted_as_a_connection_failure() throws Exception {
        int port = serve("reset", "reset");
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        assertThatThrownBy(() -> client(meters).callIdempotent("payment", HttpMethod.POST, "http://127.0.0.1:" + port + "/v1/payments", Map.of("Idempotency-Key", "k3"), Map.of("a", 1)))
                .isInstanceOf(TransientFailure.class);
        assertThat(accepted.get()).isEqualTo(2);
        assertThat(meters.counter("reloop_downstream_calls_total", "caller", "orders-service", "target", "payment", "outcome", "connection").count()).isEqualTo(1.0);
    }

    @Test
    void a_write_without_replay_makes_a_single_attempt() throws Exception {
        int port = serve("reset", "ok");
        assertThatThrownBy(() -> client(new SimpleMeterRegistry()).call("payment", false, HttpMethod.POST, "http://127.0.0.1:" + port + "/x", Map.of(), Map.of("a", 1)))
                .isInstanceOf(TransientFailure.class);
        assertThat(accepted.get()).isEqualTo(1);
    }

    @Test
    void the_circuit_state_is_published_as_a_gauge() throws Exception {
        int port = serve("ok");
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        client(meters).call("catalog", true, HttpMethod.GET, "http://127.0.0.1:" + port + "/x", Map.of(), null);
        assertThat(meters.get("reloop_downstream_circuit_state").tag("target", "catalog").gauge().value()).isEqualTo(0.0);
    }
}
