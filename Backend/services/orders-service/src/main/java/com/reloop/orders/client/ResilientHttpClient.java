package com.reloop.orders.client;

import java.io.IOException;
import java.net.http.HttpClient;
import java.net.http.HttpTimeoutException;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Supplier;

import com.reloop.common.config.CorrelationFilter;
import com.reloop.orders.config.DownstreamProperties;
import com.reloop.orders.exception.ConnectionFailure;
import com.reloop.orders.exception.TransientFailure;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import io.github.resilience4j.bulkhead.Bulkhead;
import io.github.resilience4j.bulkhead.BulkheadConfig;
import io.github.resilience4j.bulkhead.BulkheadFullException;
import io.github.resilience4j.circuitbreaker.CallNotPermittedException;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.circuitbreaker.CircuitBreakerConfig;
import io.github.resilience4j.core.IntervalFunction;
import io.github.resilience4j.retry.Retry;
import io.github.resilience4j.retry.RetryConfig;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import tools.jackson.databind.json.JsonMapper;

/**
 * Appels sortants résilients vers catalog / inventory / payment : timeout (connexion et lecture), bulkhead (appels
 * concurrents bornés), circuit breaker (ouvert après des échecs TECHNIQUES répétés, jamais pour un 4xx métier), et retry
 * avec backoff exponentiel UNIQUEMENT quand c'est sûr (lectures, opérations portant une Idempotency-Key).
 * Un timeout ne prouve jamais un refus : l'appelant reçoit une {@link TransientFailure}, pas un échec métier.
 */
@Component
public class ResilientHttpClient {
    private static final Logger log = LoggerFactory.getLogger(ResilientHttpClient.class);

    private record Guard(CircuitBreaker breaker, Bulkhead bulkhead, Retry retry, Retry connectionRetry) {}

    private final RestClient rest;
    private final JsonMapper mapper;
    private final DownstreamProperties props;
    private final MeterRegistry meters;
    private final Map<String, Guard> guards = new ConcurrentHashMap<>();

    public ResilientHttpClient(JsonMapper mapper, DownstreamProperties props, MeterRegistry meters) {
        this.mapper = mapper;
        this.props = props;
        this.meters = meters;
        HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofMillis(props.connectTimeoutMs())).build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(Duration.ofMillis(props.readTimeoutMs()));
        this.rest = RestClient.builder().requestFactory(factory)
                .defaultStatusHandler(HttpStatusCode::isError, (req, res) -> { /* les 4xx sont des réponses métier, gérées par l'appelant */ })
                .build();
    }

    public DownstreamProperties props() { return props; }

    private Guard guard(String name) {
        return guards.computeIfAbsent(name, n -> {
            CircuitBreaker breaker = CircuitBreaker.of(n, CircuitBreakerConfig.custom()
                    .slidingWindowType(CircuitBreakerConfig.SlidingWindowType.COUNT_BASED)
                    .slidingWindowSize(10).minimumNumberOfCalls(5).failureRateThreshold(50f)
                    .waitDurationInOpenState(Duration.ofSeconds(10)).permittedNumberOfCallsInHalfOpenState(2)
                    .automaticTransitionFromOpenToHalfOpenEnabled(true)
                    .recordExceptions(TransientFailure.class).build());
            // 0 = fermé (normal), 1 = demi-ouvert, 2 = ouvert (les appels sont refusés sans être tentés)
            Gauge.builder("reloop_downstream_circuit_state", breaker, b -> switch (b.getState()) {
                case CLOSED, DISABLED -> 0;
                case HALF_OPEN -> 1;
                default -> 2;
            }).tag("caller", "orders-service").tag("target", n).description("État du disjoncteur vers un service appelé").register(meters);
            return new Guard(breaker,
                    Bulkhead.of(n, BulkheadConfig.custom().maxConcurrentCalls(10).maxWaitDuration(Duration.ofMillis(200)).build()),
                    Retry.of(n, RetryConfig.custom().maxAttempts(3)
                            .intervalFunction(IntervalFunction.ofExponentialBackoff(Duration.ofMillis(150), 2.0))
                            .retryExceptions(TransientFailure.class).build()),
                    // Demande à clé d'idempotence : on rejoue UNE fois, seulement si la connexion a été coupée avant toute réponse (jamais après un délai dépassé : l'issue serait inconnue).
                    Retry.of(n + "-connexion", RetryConfig.custom().maxAttempts(2)
                            .intervalFunction(IntervalFunction.of(Duration.ofMillis(100)))
                            .retryExceptions(ConnectionFailure.class).build()));
        });
    }

    /** @param retrySafe vrai pour une lecture ou une opération idempotente (clé d'idempotence) ; faux pour un effet non rejouable. */
    public DownstreamResponse call(String name, boolean retrySafe, HttpMethod method, String url, Map<String, String> headers, Object body) {
        return call(name, retrySafe ? Replay.ALL : Replay.NONE, method, url, headers, body);
    }

    /** Écriture portant une Idempotency-Key : rejouée une seule fois après une connexion coupée, jamais après un délai dépassé (le service a pu agir : on consulte, on ne rejoue pas). */
    public DownstreamResponse callIdempotent(String name, HttpMethod method, String url, Map<String, String> headers, Object body) {
        return call(name, Replay.CONNECTION_ONLY, method, url, headers, body);
    }

    private enum Replay { NONE, ALL, CONNECTION_ONLY }

    private DownstreamResponse call(String name, Replay mode, HttpMethod method, String url, Map<String, String> headers, Object body) {
        Guard g = guard(name);
        Supplier<DownstreamResponse> s = () -> exchange(name, method, url, headers, body);
        s = Bulkhead.decorateSupplier(g.bulkhead(), s);
        s = CircuitBreaker.decorateSupplier(g.breaker(), s);
        if (mode == Replay.ALL) s = io.github.resilience4j.retry.Retry.decorateSupplier(g.retry(), s);
        if (mode == Replay.CONNECTION_ONLY) s = io.github.resilience4j.retry.Retry.decorateSupplier(g.connectionRetry(), s);
        long started = System.nanoTime();
        String outcome = "ok";
        try {
            DownstreamResponse r = s.get();
            if (r.status() >= 400) outcome = "refused";
            return r;
        } catch (CallNotPermittedException e) {
            outcome = "circuit_open";
            throw new TransientFailure(name + " : circuit ouvert");
        } catch (BulkheadFullException e) {
            outcome = "bulkhead_full";
            throw new TransientFailure(name + " : trop d'appels concurrents (bulkhead)");
        } catch (TransientFailure e) {
            outcome = e instanceof ConnectionFailure ? "connection" : e.getMessage() != null && e.getMessage().contains("timed out") ? "timeout" : "failure";
            throw e;
        } finally {
            // Mesures par service appelé et par issue (catégories seulement : jamais d'identifiant ni de contenu).
            meters.counter("reloop_downstream_calls_total", "caller", "orders-service", "target", name, "outcome", outcome).increment();
            Timer.builder("reloop_downstream_call_seconds").tag("caller", "orders-service").tag("target", name).publishPercentileHistogram().register(meters)
                    .record(System.nanoTime() - started, java.util.concurrent.TimeUnit.NANOSECONDS);
        }
    }

    private DownstreamResponse exchange(String name, HttpMethod method, String url, Map<String, String> headers, Object body) {
        try {
            RestClient.RequestBodySpec spec = rest.method(method).uri(url).headers(h -> {
                headers.forEach(h::set);
                String corr = MDC.get(CorrelationFilter.MDC_KEY);
                if (corr != null) h.set(CorrelationFilter.HEADER, corr);
            });
            if (body != null) spec = spec.contentType(MediaType.APPLICATION_JSON).body(mapper.writeValueAsString(body));
            ResponseEntity<String> r = spec.retrieve().toEntity(String.class);
            int status = r.getStatusCode().value();
            if (status >= 500) throw new TransientFailure(name + " : HTTP " + status);
            String text = r.getBody();
            Map<String, Object> parsed = new LinkedHashMap<>();
            if (text != null && !text.isBlank() && text.trim().startsWith("{")) {
                @SuppressWarnings("unchecked") Map<String, Object> m = mapper.readValue(text, Map.class);
                parsed = m;
            }
            return new DownstreamResponse(status, parsed);
        } catch (ResourceAccessException e) {
            log.warn("{} injoignable ou trop lent : {}", name, e.getMessage());
            String detail = name + " : " + (e.getMessage() == null ? "erreur réseau" : e.getMessage());
            if (isTimeout(e)) throw new TransientFailure(detail + " (timed out)");
            throw new ConnectionFailure(detail);
        }
    }

    /** Délai dépassé (lecture ou connexion) : l'issue est inconnue. Toute autre erreur d'entrée-sortie est une connexion coupée. */
    private static boolean isTimeout(Throwable e) {
        for (Throwable t = e; t != null && t.getCause() != t; t = t.getCause()) {
            if (t instanceof HttpTimeoutException || t instanceof java.net.SocketTimeoutException) return true;
        }
        return false;
    }

    public Map<String, String> circuitStates() {
        Map<String, String> out = new LinkedHashMap<>();
        guards.forEach((n, g) -> out.put(n, g.breaker().getState().name()));
        return out;
    }
}
