package com.reloop.stock.grpc;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.TimeUnit;

import io.grpc.ForwardingServerCall.SimpleForwardingServerCall;
import io.grpc.ForwardingServerCallListener.SimpleForwardingServerCallListener;
import io.grpc.Metadata;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.grpc.ServerInterceptor;
import io.grpc.Status;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.security.oauth2.jwt.BadJwtException;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.security.oauth2.jwt.JwtException;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationConverter;
import org.springframework.stereotype.Component;

/**
 * Les filtres HTTP de Spring Security ne voient pas le port gRPC : cet intercepteur applique la même règle avec les MÊMES objets
 * (décodeur : signature RS256, issuer, audience, expiration ; convertisseur de rôles) puis les rôles par méthode. Refus par défaut :
 * une méthode absente de la table est interdite. Compte aussi chaque appel (métrique reloop_grpc_server_requests). Le jeton n'est jamais journalisé.
 */
@Component
public class GrpcAuthInterceptor implements ServerInterceptor {
    static final Metadata.Key<String> AUTHORIZATION = Metadata.Key.of("authorization", Metadata.ASCII_STRING_MARSHALLER);
    static final Metadata.Key<String> CORRELATION = Metadata.Key.of("x-correlation-id", Metadata.ASCII_STRING_MARSHALLER);
    private static final Logger log = LoggerFactory.getLogger(GrpcAuthInterceptor.class);
    /** Un appel plus long que cela est journalisé même réussi : la marge avant l'échéance du client (2 s) est entamée. */
    static final long SLOW_MILLIS = 1000;

    private static final Map<String, Set<String>> ROLES = Map.of(
            InventoryAvailabilityGrpc.getStreamStockMovementsMethod().getFullMethodName(),
            Set.of("admin", "analyst", "logistics", "service_account"),                                            // comme GET /v1/inventory/movements
            InventoryAvailabilityGrpc.getBatchGetAvailabilityMethod().getFullMethodName(),
            Set.of("admin", "catalog_manager", "analyst", "logistics", "sales", "customer", "service_account"),   // comme GET /v1/availability
            InventoryAvailabilityGrpc.getBatchListCertifiedUnitsMethod().getFullMethodName(),
            Set.of("admin", "catalog_manager", "analyst", "logistics", "service_account"));

    private final JwtDecoder decoder;
    private final JwtAuthenticationConverter converter;
    private final MeterRegistry meters;

    public GrpcAuthInterceptor(JwtDecoder decoder, JwtAuthenticationConverter converter, MeterRegistry meters) {
        this.decoder = decoder;
        this.converter = converter;
        this.meters = meters;
    }

    @Override
    public <Q, R> ServerCall.Listener<Q> interceptCall(ServerCall<Q, R> call, Metadata headers, ServerCallHandler<Q, R> next) {
        String method = call.getMethodDescriptor().getFullMethodName();
        String correlation = headers.get(CORRELATION);
        long started = System.nanoTime();
        ServerCall<Q, R> measured = measured(call, method, correlation, started);

        String header = headers.get(AUTHORIZATION);
        if (header == null || !header.regionMatches(true, 0, "Bearer ", 0, 7)) {
            return refuse(measured, Status.UNAUTHENTICATED.withDescription("jeton Bearer requis"), method, correlation, null, null);
        }
        Jwt jwt;
        try {
            jwt = decoder.decode(header.substring(7).trim());
        } catch (BadJwtException e) {
            return refuse(measured, Status.UNAUTHENTICATED.withDescription("jeton invalide"), method, correlation, null, null);
        } catch (JwtException e) {   // clés JWKS injoignables : on ne sait pas valider, donc on n'accepte pas
            return refuse(measured, Status.UNAVAILABLE.withDescription("validation du jeton impossible"), method, correlation, null, null);
        }
        List<String> authorities = converter.convert(jwt).getAuthorities().stream().map(a -> a.getAuthority()).toList();
        boolean allowed = ROLES.getOrDefault(method, Set.of()).stream().anyMatch(role -> authorities.contains("ROLE_" + role));
        if (!allowed) {
            return refuse(measured, Status.PERMISSION_DENIED.withDescription("rôle insuffisant"), method, correlation, jwt.getSubject(), authorities);
        }
        return new SimpleForwardingServerCallListener<>(next.startCall(measured, headers)) {
            @Override
            public void onCancel() {   // le client a abandonné (échéance dépassée ou connexion perdue) : sans cette ligne, un appel perdu ne laisse aucune trace côté serveur
                log.warn("gRPC annulé par le client méthode={} durée_ms={} correlation_id={}", method, (System.nanoTime() - started) / 1_000_000, correlation);
                super.onCancel();
            }
        };
    }

    private <Q, R> ServerCall<Q, R> measured(ServerCall<Q, R> call, String method, String correlation, long started) {
        Timer.Sample sample = Timer.start(meters);
        return new SimpleForwardingServerCall<>(call) {
            @Override
            public void close(Status status, Metadata trailers) {
                sample.stop(Timer.builder("reloop.grpc.server.requests").tag("method", method).tag("status", status.getCode().name())
                        .publishPercentileHistogram().maximumExpectedValue(java.time.Duration.ofNanos(TimeUnit.SECONDS.toNanos(5))).register(meters));
                long millis = (System.nanoTime() - started) / 1_000_000;
                if (millis >= SLOW_MILLIS || !status.isOk()) {
                    log.warn("gRPC {} méthode={} durée_ms={} correlation_id={}", status.getCode(), method, millis, correlation);
                }
                super.close(status, trailers);
            }
        };
    }

    private static <Q, R> ServerCall.Listener<Q> refuse(ServerCall<Q, R> call, Status status, String method, String correlation,
                                                        String subject, List<String> roles) {
        log.warn("gRPC refus {} méthode={} sub={} rôles={} correlation_id={}", status.getCode(), method, subject, roles, correlation);
        call.close(status, new Metadata());
        return new ServerCall.Listener<>() {};
    }
}
