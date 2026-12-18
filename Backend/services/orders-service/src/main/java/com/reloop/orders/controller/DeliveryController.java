package com.reloop.orders.controller;

import java.util.List;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.PositionRequest;
import com.reloop.orders.dto.TrackingResponse;
import com.reloop.orders.dto.AssignRequest;
import com.reloop.orders.dto.AvailabilityRequest;
import com.reloop.orders.dto.ConfirmDeliveryRequest;
import com.reloop.orders.dto.CourierResponse;
import com.reloop.orders.dto.CreateCourierRequest;
import com.reloop.orders.dto.DeliveryDetailResponse;
import com.reloop.orders.dto.DeliveryPageResponse;
import com.reloop.orders.dto.DeliveryReasonRequest;
import com.reloop.orders.dto.IncidentRequest;
import com.reloop.orders.dto.ReceiveReturnRequest;
import com.reloop.orders.dto.SuggestionResponse;
import com.reloop.orders.service.DeliveryService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;

/**
 * API REST de livraison : /v1/deliveries (liste, détail, actions), /v1/couriers (livreurs) et l'espace du livreur. Contrôleur mince : droits par rôle ici, règles et contrôle d'objet dans
 * DeliveryService. L'en-tête Idempotency-Key est facultatif sur les actions : rejouée, une action ne produit jamais un second effet.
 */
@RestController
@RequiredArgsConstructor
@RequestMapping("/v1")
public class DeliveryController {
    private final DeliveryService service;

    private static String key(String k) {
        if (k != null && (k.length() < 8 || k.length() > 128)) throw new ApiException(422, "VALIDATION_ERROR", "Idempotency-Key : 8 à 128 caractères");
        return k;
    }

    // ---- lecture (logistique, administration, analyse ; le livreur ne voit que ses missions) -------------------------------------------
    @GetMapping("/deliveries")
    @PreAuthorize("hasAnyRole('admin','logistics','analyst','courier')")
    public DeliveryPageResponse list(@AuthenticationPrincipal Jwt jwt, @RequestParam(required = false) String state, @RequestParam(name = "courier_id", required = false) Long courierId,
                                     @RequestParam(defaultValue = "false") boolean unassigned, @RequestParam(required = false) String q, @RequestParam(defaultValue = "1") int page,
                                     @RequestParam(name = "page_size", defaultValue = "20") int pageSize) {
        if (page < 1 || pageSize < 1 || pageSize > 100) throw new ApiException(422, "VALIDATION_ERROR", "page ≥ 1 et 1 ≤ page_size ≤ 100");
        return service.list(jwt, state, courierId, unassigned, q, page, pageSize);
    }

    @GetMapping("/deliveries/{id}")
    @PreAuthorize("hasAnyRole('admin','logistics','analyst','courier')")
    public DeliveryDetailResponse get(@PathVariable long id, @AuthenticationPrincipal Jwt jwt) {
        return service.detail(id, jwt);
    }

    @GetMapping("/deliveries/{id}/suggestion")
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public SuggestionResponse suggestion(@PathVariable long id) {
        return service.suggest(id);
    }

    // ---- logistique -------------------------------------------------------------------------------------------------------------------
    @PostMapping("/deliveries/{id}/ready")
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public DeliveryDetailResponse ready(@PathVariable long id, @RequestHeader(name = "Idempotency-Key", required = false) String k, @AuthenticationPrincipal Jwt jwt) {
        return service.markReady(id, jwt, key(k));
    }

    @PostMapping("/deliveries/{id}/assign")
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public DeliveryDetailResponse assign(@PathVariable long id, @Valid @RequestBody AssignRequest in, @RequestHeader(name = "Idempotency-Key", required = false) String k,
                                         @AuthenticationPrincipal Jwt jwt) {
        return service.assign(id, in, jwt, key(k));
    }

    @PostMapping("/deliveries/{id}/reassign")
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public DeliveryDetailResponse reassign(@PathVariable long id, @Valid @RequestBody AssignRequest in, @RequestHeader(name = "Idempotency-Key", required = false) String k,
                                           @AuthenticationPrincipal Jwt jwt) {
        return service.reassign(id, in, jwt, key(k));
    }

    @PostMapping("/deliveries/{id}/unassign")
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public DeliveryDetailResponse unassign(@PathVariable long id, @Valid @RequestBody DeliveryReasonRequest in, @RequestHeader(name = "Idempotency-Key", required = false) String k,
                                           @AuthenticationPrincipal Jwt jwt) {
        return service.unassign(id, in.reason(), jwt, key(k));
    }

    @PostMapping("/deliveries/{id}/return")
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public DeliveryDetailResponse startReturn(@PathVariable long id, @Valid @RequestBody DeliveryReasonRequest in, @RequestHeader(name = "Idempotency-Key", required = false) String k,
                                              @AuthenticationPrincipal Jwt jwt) {
        return service.startReturn(id, in.reason(), jwt, key(k));
    }

    @PostMapping("/deliveries/{id}/return/receive")
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public DeliveryDetailResponse receiveReturn(@PathVariable long id, @Valid @RequestBody ReceiveReturnRequest in, @RequestHeader(name = "Idempotency-Key", required = false) String k,
                                                @AuthenticationPrincipal Jwt jwt) {
        return service.receiveReturn(id, in, jwt, key(k));
    }

    // ---- livreurs : profils et disponibilités -----------------------------------------------------------------------------------------
    @GetMapping("/couriers")
    @PreAuthorize("hasAnyRole('admin','logistics','analyst')")
    public List<CourierResponse> couriers() {
        return service.courierList();
    }

    @PostMapping("/couriers")
    @PreAuthorize("hasRole('admin')")
    public CourierResponse createCourier(@Valid @RequestBody CreateCourierRequest in, @AuthenticationPrincipal Jwt jwt) {
        return service.createCourier(in, jwt);
    }

    @PutMapping("/couriers/{id}/active")
    @PreAuthorize("hasRole('admin')")
    public CourierResponse setActive(@PathVariable long id, @Valid @RequestBody AvailabilityRequest in) {
        return service.setActive(id, in.available());
    }

    // ---- espace livreur : mon profil et mes missions -------------------------------------------------------------------------------
    @GetMapping("/couriers/me")
    @PreAuthorize("hasRole('courier')")
    public CourierResponse me(@AuthenticationPrincipal Jwt jwt) {
        return service.meView(jwt);
    }

    @PutMapping("/couriers/me/availability")
    @PreAuthorize("hasRole('courier')")
    public CourierResponse availability(@Valid @RequestBody AvailabilityRequest in, @AuthenticationPrincipal Jwt jwt) {
        return service.setAvailability(jwt, in.available());
    }

    @PostMapping("/deliveries/{id}/pickup")
    @PreAuthorize("hasRole('courier')")
    public DeliveryDetailResponse pickup(@PathVariable long id, @RequestHeader(name = "Idempotency-Key", required = false) String k, @AuthenticationPrincipal Jwt jwt) {
        return service.pickup(id, jwt, key(k));
    }

    @PostMapping("/deliveries/{id}/start")
    @PreAuthorize("hasRole('courier')")
    public DeliveryDetailResponse start(@PathVariable long id, @RequestHeader(name = "Idempotency-Key", required = false) String k, @AuthenticationPrincipal Jwt jwt) {
        return service.start(id, jwt, key(k));
    }

    @PostMapping("/deliveries/{id}/confirm")
    @PreAuthorize("hasRole('courier')")
    public DeliveryDetailResponse confirm(@PathVariable long id, @Valid @RequestBody(required = false) ConfirmDeliveryRequest in, @RequestHeader(name = "Idempotency-Key", required = false) String k,
                                          @AuthenticationPrincipal Jwt jwt) {
        return service.confirm(id, in, jwt, key(k));
    }

    @PostMapping("/deliveries/{id}/incident")
    @PreAuthorize("hasRole('courier')")
    public DeliveryDetailResponse incident(@PathVariable long id, @Valid @RequestBody IncidentRequest in, @RequestHeader(name = "Idempotency-Key", required = false) String k,
                                           @AuthenticationPrincipal Jwt jwt) {
        return service.incident(id, in, jwt, key(k));
    }

    /** Suivi sur carte d'une commande (client propriétaire ou personnel). */
    @GetMapping("/orders/{id}/tracking")
    @PreAuthorize("hasAnyRole('admin','analyst','logistics','sales','customer')")
    public TrackingResponse tracking(@PathVariable long id, @AuthenticationPrincipal Jwt jwt) {
        return service.trackingByOrder(id, jwt);
    }

    @GetMapping("/deliveries/{id}/position")
    @PreAuthorize("hasAnyRole('admin','logistics','analyst','courier')")
    public TrackingResponse position(@PathVariable long id, @AuthenticationPrincipal Jwt jwt) {
        return service.trackingByMission(id, jwt);
    }

    @PutMapping("/deliveries/{id}/position")
    @PreAuthorize("hasRole('courier')")
    public TrackingResponse reportPosition(@PathVariable long id, @Valid @RequestBody PositionRequest in, @AuthenticationPrincipal Jwt jwt) {
        return service.reportPosition(id, in, jwt);
    }
}
