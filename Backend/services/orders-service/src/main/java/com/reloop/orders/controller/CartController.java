package com.reloop.orders.controller;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.CartActivityRequest;
import com.reloop.orders.service.CartService;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;

/** API REST /v1/carts : activité du panier du client connecté (source de l'alerte « panier abandonné », ADR-039). */
@RestController
@RequestMapping("/v1/carts")
public class CartController {
    private final CartService carts;

    public CartController(CartService carts) {
        this.carts = carts;
    }

    /** Signale l'état courant du panier. Réservé aux clients : le personnel n'a pas de panier. */
    @PostMapping("/activity")
    @PreAuthorize("hasRole('customer')")
    public ResponseEntity<String> activity(@RequestHeader("Idempotency-Key") String key, @Valid @RequestBody CartActivityRequest in,
                                           @AuthenticationPrincipal Jwt jwt) {
        if (key.length() < 8 || key.length() > 128) throw new ApiException(422, "VALIDATION_ERROR", "Idempotency-Key : 8 à 128 caractères");
        return carts.record(in, key, jwt);
    }
}
