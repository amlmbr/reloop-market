package com.reloop.payment.controller;

import java.util.UUID;

import com.reloop.common.exception.ApiException;
import com.reloop.common.service.IdempotencyService;
import com.reloop.common.service.IdempotencyService.Result;
import com.reloop.payment.dto.CreatePaymentRequest;
import com.reloop.payment.dto.PaymentResponse;
import com.reloop.payment.service.PaymentService;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;

/** API REST /v1/payments : paiement idempotent, tentatives, nouvelle tentative explicite. */
@RestController
@RequestMapping("/v1/payments")
public class PaymentController {
    private final PaymentService service;
    private final IdempotencyService idem;

    public PaymentController(PaymentService service, IdempotencyService idem) {
        this.service = service;
        this.idem = idem;
    }

    @PostMapping
    @PreAuthorize("hasAnyRole('admin','service_account')")
    public ResponseEntity<String> create(@RequestHeader("Idempotency-Key") String key,
                                         @RequestHeader(name = "X-Simulate", required = false) String simulate,
                                         @Valid @RequestBody CreatePaymentRequest in, @AuthenticationPrincipal Jwt jwt) {
        ResponseEntity<String> response = idem.execute("POST /v1/payments", jwt.getSubject(), key, in,
                () -> new Result<>(201, service.create(in, key, simulate)));
        // Simulation d'une réponse perdue : le paiement est déjà validé en base, mais l'appelant n'obtient pas la réponse à temps.
        if (service.props().simulationEnabled() && "slow-success".equals(simulate)) {
            try { Thread.sleep(service.props().slowMillis()); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        }
        return response;
    }

    @GetMapping
    @PreAuthorize("hasAnyRole('admin','service_account')")
    public PaymentResponse byOrder(@RequestParam("order_id") long orderId) {
        return service.byOrder(orderId).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "aucun paiement pour cette commande"));
    }

    @GetMapping("/{id}")
    @PreAuthorize("hasAnyRole('admin','service_account')")
    public PaymentResponse byId(@PathVariable UUID id) { return service.byId(id); }
}
