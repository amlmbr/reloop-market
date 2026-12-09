package com.reloop.payment.service;

import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import com.reloop.common.exception.ApiException;
import com.reloop.payment.config.PaymentProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Client de l'API Stripe (mode test) : page de paiement hébergée (Checkout), lecture de la session et remboursement. Appels HTTP directs (JDK), corps
 * `application/x-www-form-urlencoded`, clé d'idempotence sur chaque écriture. La clé secrète n'est jamais journalisée ni renvoyée ; une erreur du fournisseur est
 * traduite en 502 avec son message public (jamais la requête). Aucune donnée de carte ne transite par ce service : le client la saisit sur la page de Stripe.
 */
@Component
public class StripeGateway {
    private static final Logger log = LoggerFactory.getLogger(StripeGateway.class);

    /** Session de paiement telle que renvoyée par Stripe (seulement les champs utiles). */
    public record Session(String id, String url, long expiresAt, String status, String paymentStatus, String paymentIntent) {}

    private final PaymentProperties props;
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
    private final JsonMapper json = JsonMapper.builder().build();

    public StripeGateway(PaymentProperties props) { this.props = props; }

    /** Crée une session Checkout pour une commande (un seul article « Commande ReLoop n° … » du montant exact calculé par le serveur). */
    public Session createCheckoutSession(long orderId, long amountCents, String currency, String returnUrl, String idemKey) {
        Map<String, String> f = new LinkedHashMap<>();
        f.put("mode", "payment");
        f.put("payment_method_types[0]", "card");
        f.put("client_reference_id", String.valueOf(orderId));
        f.put("metadata[order_id]", String.valueOf(orderId));
        f.put("payment_intent_data[metadata][order_id]", String.valueOf(orderId));
        f.put("line_items[0][quantity]", "1");
        f.put("line_items[0][price_data][currency]", currency.toLowerCase(Locale.ROOT));
        f.put("line_items[0][price_data][unit_amount]", String.valueOf(amountCents));
        f.put("line_items[0][price_data][product_data][name]", "Commande ReLoop n° " + orderId);
        String sep = returnUrl.contains("?") ? "&" : "?";
        f.put("success_url", returnUrl + sep + "result=success&session_id={CHECKOUT_SESSION_ID}");
        f.put("cancel_url", returnUrl + sep + "result=cancel");
        int minutes = Math.max(30, props.stripe().sessionMinutes());                         // Stripe n'accepte pas moins de 30 minutes
        f.put("expires_at", String.valueOf(Instant.now().plusSeconds(minutes * 60L).getEpochSecond()));
        return session(call("POST", "/v1/checkout/sessions", f, idemKey));
    }

    public Session retrieve(String sessionId) {
        return session(call("GET", "/v1/checkout/sessions/" + sessionId, null, null));
    }

    /** Remboursement total de l'intention de paiement ; renvoie l'identifiant du remboursement (re_…). */
    public String refund(String paymentIntent, String idemKey) {
        Map<String, String> f = new LinkedHashMap<>();
        f.put("payment_intent", paymentIntent);
        f.put("reason", "requested_by_customer");
        return call("POST", "/v1/refunds", f, idemKey).path("id").asText();
    }

    private static Session session(JsonNode n) {
        return new Session(n.path("id").asText(null), n.path("url").asText(null), n.path("expires_at").asLong(0), n.path("status").asText(null),
                n.path("payment_status").asText(null), n.path("payment_intent").isTextual() ? n.path("payment_intent").asText() : n.path("payment_intent").path("id").asText(null));
    }

    private JsonNode call(String method, String path, Map<String, String> form, String idemKey) {
        PaymentProperties.Stripe s = props.stripe();
        if (s == null || s.secretKey() == null || s.secretKey().isBlank()) {
            throw new ApiException(503, "PROVIDER_NOT_CONFIGURED", "le fournisseur de paiement n'est pas configuré (clé secrète absente)");
        }
        HttpRequest.Builder b = HttpRequest.newBuilder(URI.create(s.baseUrl() + path)).timeout(Duration.ofSeconds(15))
                .header("Authorization", "Bearer " + s.secretKey()).header("Stripe-Version", "2024-06-20");
        if (idemKey != null) b.header("Idempotency-Key", idemKey);
        if (form != null) {
            StringBuilder body = new StringBuilder();
            form.forEach((k, v) -> {
                if (body.length() > 0) body.append('&');
                body.append(URLEncoder.encode(k, StandardCharsets.UTF_8)).append('=').append(URLEncoder.encode(v, StandardCharsets.UTF_8));
            });
            b.header("Content-Type", "application/x-www-form-urlencoded").method(method, HttpRequest.BodyPublishers.ofString(body.toString()));
        } else {
            b.method(method, HttpRequest.BodyPublishers.noBody());
        }
        HttpResponse<String> r;
        try {
            r = http.send(b.build(), HttpResponse.BodyHandlers.ofString());
        } catch (IOException e) {
            throw new ApiException(503, "PROVIDER_UNREACHABLE", "fournisseur de paiement injoignable");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new ApiException(503, "PROVIDER_UNREACHABLE", "appel interrompu");
        }
        JsonNode n;
        try {
            n = json.readTree(r.body());
        } catch (JacksonException e) {
            throw new ApiException(502, "PROVIDER_ERROR", "réponse illisible du fournisseur de paiement (HTTP " + r.statusCode() + ")");
        }
        if (r.statusCode() / 100 != 2) {
            String message = n.path("error").path("message").asText("erreur du fournisseur");
            log.warn("Stripe {} {} -> HTTP {} {}", method, path, r.statusCode(), n.path("error").path("code").asText(""));
            throw new ApiException(r.statusCode() / 100 == 5 ? 503 : 502, "PROVIDER_ERROR", "fournisseur de paiement : " + message);
        }
        return n;
    }
}
