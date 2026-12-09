package com.reloop.payment.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import com.reloop.common.exception.ApiException;
import com.reloop.payment.config.PaymentProperties;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/** Client Stripe contre un FAUX serveur local (aucun appel réseau réel) : requête formée comme Stripe l'attend, réponses lues, erreurs traduites. */
class StripeGatewayTest {
    private HttpServer server;
    private final List<String> requests = new ArrayList<>();
    private int status = 200;
    private String body = "{}";

    @BeforeEach
    void start() throws Exception {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", ex -> {
            String in = new String(ex.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            requests.add(ex.getRequestMethod() + " " + ex.getRequestURI() + " auth=" + ex.getRequestHeaders().getFirst("Authorization") + " idem="
                    + ex.getRequestHeaders().getFirst("Idempotency-Key") + " body=" + in);
            byte[] out = body.getBytes(StandardCharsets.UTF_8);
            ex.sendResponseHeaders(status, out.length);
            ex.getResponseBody().write(out);
            ex.close();
        });
        server.start();
    }

    @AfterEach
    void stop() { server.stop(0); }

    private StripeGateway gateway(String key) {
        String url = "http://127.0.0.1:" + server.getAddress().getPort();
        return new StripeGateway(new PaymentProperties(0, false, 0, "stripe", new PaymentProperties.Stripe(key, "whsec_x", url, "http://app/return", "app://return", 30)));
    }

    @Test
    void createsACheckoutSessionWithTheExactAmountAndAnIdempotencyKey() {
        body = "{\"id\":\"cs_test_1\",\"url\":\"https://checkout.stripe.com/c/pay/cs_test_1\",\"expires_at\":1800000000,\"status\":\"open\",\"payment_status\":\"unpaid\",\"payment_intent\":null}";
        StripeGateway.Session s = gateway("sk_test_abc").createCheckoutSession(85, 5000, "EUR", "http://app/return?order=85", "order-85-session-1");
        assertEquals("cs_test_1", s.id());
        assertEquals("open", s.status());
        assertEquals(1800000000L, s.expiresAt());
        String r = requests.get(0);
        assertTrue(r.startsWith("POST /v1/checkout/sessions auth=Bearer sk_test_abc idem=order-85-session-1"), r);
        assertTrue(r.contains("line_items%5B0%5D%5Bprice_data%5D%5Bunit_amount%5D=5000"), r);
        assertTrue(r.contains("line_items%5B0%5D%5Bprice_data%5D%5Bcurrency%5D=eur"), r);
        assertTrue(r.contains("client_reference_id=85"), r);
        assertTrue(r.contains("success_url=http%3A%2F%2Fapp%2Freturn%3Forder%3D85%26result%3Dsuccess"), r);
    }

    @Test
    void readsAPaidSession() {
        body = "{\"id\":\"cs_test_1\",\"status\":\"complete\",\"payment_status\":\"paid\",\"payment_intent\":\"pi_test_9\",\"expires_at\":1800000000}";
        StripeGateway.Session s = gateway("sk_test_abc").retrieve("cs_test_1");
        assertEquals("paid", s.paymentStatus());
        assertEquals("pi_test_9", s.paymentIntent());
        assertTrue(requests.get(0).startsWith("GET /v1/checkout/sessions/cs_test_1"));
    }

    @Test
    void refundsAPaymentIntent() {
        body = "{\"id\":\"re_test_5\",\"status\":\"succeeded\"}";
        assertEquals("re_test_5", gateway("sk_test_abc").refund("pi_test_9", "refund-1"));
        assertTrue(requests.get(0).contains("payment_intent=pi_test_9"));
        assertTrue(requests.get(0).contains("idem=refund-1"));
    }

    @Test
    void translatesAProviderErrorWithoutLeakingTheRequest() {
        status = 402;
        body = "{\"error\":{\"code\":\"card_declined\",\"message\":\"Your card was declined.\"}}";
        ApiException e = assertThrows(ApiException.class, () -> gateway("sk_test_abc").retrieve("cs_test_1"));
        assertEquals(502, e.status());
        assertTrue(e.getMessage().contains("Your card was declined."));
        assertTrue(!e.getMessage().contains("sk_test_abc"));
    }

    @Test
    void refusesToCallWithoutASecretKey() {
        ApiException e = assertThrows(ApiException.class, () -> gateway("").retrieve("cs_test_1"));
        assertEquals(503, e.status());
        assertTrue(requests.isEmpty());
    }
}
