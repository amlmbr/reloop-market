package com.reloop.orders.controller;

import java.util.List;
import java.util.Map;

import com.reloop.orders.dto.PublishOffersRequest;
import com.reloop.orders.dto.QuoteResponse;
import com.reloop.orders.service.OfferService;
import jakarta.validation.Valid;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;

/** API REST /v1/offers : offres « acheté avec » et devis d'un panier avec remises. */
@RestController
@RequestMapping("/v1/offers")
public class OfferController {
    private final OfferService offers;

    public OfferController(OfferService offers) {
        this.offers = offers;
    }

    @GetMapping
    @PreAuthorize("hasAnyRole('admin','analyst','logistics','sales','service_account','customer')")
    public Map<String, Object> list(@RequestParam("product_ids") List<Integer> productIds) {
        return Map.of("items", offers.activeFor(productIds));
    }

    /** PUT : l'ensemble publié est remplacé ; rejouer la même requête donne le même état. */
    @PutMapping
    @PreAuthorize("hasRole('admin')")
    public Map<String, Object> publish(@Valid @RequestBody PublishOffersRequest in, @AuthenticationPrincipal Jwt jwt) {
        return Map.of("published", offers.publish(in, jwt.getSubject()), "model_version", in.modelVersion());
    }

    @GetMapping("/quote")
    @PreAuthorize("hasAnyRole('admin','sales','customer')")
    public QuoteResponse quote(@RequestParam("items") List<String> items, @AuthenticationPrincipal Jwt jwt) {
        return offers.quote(items, jwt);
    }
}
