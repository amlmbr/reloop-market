package com.reloop.orders.controller;

import java.time.OffsetDateTime;
import java.util.Map;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.client.ResilientHttpClient;
import com.reloop.orders.dto.CancelOrderRequest;
import com.reloop.orders.dto.CreateOrderRequest;
import com.reloop.orders.dto.OrderDetailResponse;
import com.reloop.orders.dto.OrderPageResponse;
import com.reloop.orders.dto.OrderResponse;
import com.reloop.orders.dto.PaymentSessionRequest;
import com.reloop.orders.dto.PaymentSessionResponse;
import com.reloop.orders.dto.TransitionRequest;
import com.reloop.orders.service.OrderService;
import jakarta.validation.Valid;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;

/** API REST /v1/orders : création idempotente, lecture, transitions ; contrôle d'objet pour les clients. Plus le diagnostic d'exploitation. */
@RestController
@RequestMapping("/v1")
public class OrderController {
    private final OrderService orders;
    private final ResilientHttpClient downstream;
    private final boolean simulation;

    public OrderController(OrderService orders, ResilientHttpClient downstream, @Value("${reloop.simulation.enabled:false}") boolean simulation) {
        this.orders = orders;
        this.downstream = downstream;
        this.simulation = simulation;
    }

    @PostMapping("/orders")
    @PreAuthorize("hasAnyRole('admin','sales','customer')")
    public ResponseEntity<String> create(@RequestHeader("Idempotency-Key") String key,
                                         @RequestHeader(name = "X-Simulate-Payment", required = false) String simulate,
                                         @Valid @RequestBody CreateOrderRequest in, @AuthenticationPrincipal Jwt jwt) {
        if (key.length() < 8 || key.length() > 128) throw new ApiException(422, "VALIDATION_ERROR", "Idempotency-Key : 8 à 128 caractères");
        return orders.create(in, key, jwt, simulate);
    }

    @GetMapping("/orders")
    @PreAuthorize("hasAnyRole('admin','analyst','logistics','sales','service_account','customer')")
    public OrderPageResponse list(@AuthenticationPrincipal Jwt jwt, @RequestParam(required = false) String status,
                                  @RequestParam(required = false) OffsetDateTime from, @RequestParam(required = false) OffsetDateTime to,
                                  @RequestParam(required = false) String sort, @RequestParam(defaultValue = "1") int page,
                                  @RequestParam(name = "page_size", defaultValue = "20") int pageSize) {
        if (page < 1 || pageSize < 1 || pageSize > 100) throw new ApiException(422, "VALIDATION_ERROR", "page ≥ 1 et 1 ≤ page_size ≤ 100");
        return orders.list(jwt, status, from, to, sort, page, pageSize);
    }

    @GetMapping("/orders/{id}")
    @PreAuthorize("hasAnyRole('admin','analyst','logistics','sales','service_account','customer')")
    public OrderDetailResponse get(@PathVariable long id, @AuthenticationPrincipal Jwt jwt) { return orders.detail(id, jwt); }

    /** Page de paiement du fournisseur pour une commande en attente de paiement (Stripe, mode test). Réservée au propriétaire de la commande ou au personnel. */
    @PostMapping("/orders/{id}/payment-session")
    @PreAuthorize("hasAnyRole('admin','sales','customer')")
    public PaymentSessionResponse paymentSession(@PathVariable long id, @Valid @RequestBody PaymentSessionRequest in, @AuthenticationPrincipal Jwt jwt) {
        return orders.paymentSession(id, in.platform(), jwt);
    }

    /** Relit le paiement chez le fournisseur et fait avancer la commande immédiatement (retour de la page de paiement) : évite d'attendre la reprise planifiée. */
    @PostMapping("/orders/{id}/payment-check")
    @PreAuthorize("hasAnyRole('admin','sales','customer')")
    public OrderDetailResponse paymentCheck(@PathVariable long id, @AuthenticationPrincipal Jwt jwt) {
        return orders.paymentCheck(id, jwt);
    }

    /** Annulation avec motif, possible avant la prise en charge du colis par le livreur (voir OrderService.cancel). */
    @PostMapping("/orders/{id}/cancel")
    @PreAuthorize("hasAnyRole('admin','sales','logistics','customer')")
    public OrderDetailResponse cancel(@PathVariable long id, @Valid @RequestBody CancelOrderRequest in, @AuthenticationPrincipal Jwt jwt) {
        return orders.cancel(id, in, jwt);
    }

    @PostMapping("/orders/{id}/transitions")
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public OrderResponse transition(@PathVariable long id, @Valid @RequestBody TransitionRequest in, @AuthenticationPrincipal Jwt jwt) {
        return orders.transition(id, in.to(), jwt);
    }

    /** Diagnostic d'exploitation : états des circuit breakers et sagas non terminées (réservé à l'administration). */
    @GetMapping("/diagnostics")
    @PreAuthorize("hasRole('admin')")
    public Map<String, Object> diagnostics() {
        return Map.of("circuits", downstream.circuitStates(), "open_sagas", orders.openSagas(), "simulation_enabled", simulation);
    }
}
