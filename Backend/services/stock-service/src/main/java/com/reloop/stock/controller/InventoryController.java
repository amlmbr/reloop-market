package com.reloop.stock.controller;

import java.util.List;
import java.util.UUID;

import com.reloop.common.exception.ApiException;
import com.reloop.common.service.IdempotencyService;
import com.reloop.common.service.IdempotencyService.Result;
import com.reloop.stock.dto.AvailabilityResponse;
import com.reloop.stock.dto.MovementPageResponse;
import com.reloop.stock.dto.ReceiptRequest;
import com.reloop.stock.dto.ReleaseRequest;
import com.reloop.stock.dto.ReservationResponse;
import com.reloop.stock.dto.ReserveRequest;
import com.reloop.stock.dto.StockAdjustmentRequest;
import com.reloop.stock.dto.StockLineResponse;
import com.reloop.stock.dto.StockPageResponse;
import com.reloop.stock.dto.WarehouseResponse;
import com.reloop.stock.service.InventoryService;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;

/** API REST /v1 de stock-service : stock, mouvements, réservations, entrepôts ; droits vérifiés sur chaque route. */
@RestController
@RequestMapping("/v1")
public class InventoryController {
    private final InventoryService service;
    private final IdempotencyService idem;

    public InventoryController(InventoryService service, IdempotencyService idem) {
        this.service = service;
        this.idem = idem;
    }

    @GetMapping("/warehouses")
    @PreAuthorize("hasAnyRole('admin','analyst','logistics')")
    public List<WarehouseResponse> warehouses() { return service.warehouses(); }

    @GetMapping("/availability")
    @PreAuthorize("hasAnyRole('admin','catalog_manager','analyst','logistics','sales','customer','service_account')")
    public List<AvailabilityResponse> availability(@RequestParam("product_ids") List<Integer> productIds) {
        if (productIds.isEmpty() || productIds.size() > 100 || productIds.stream().anyMatch(i -> i == null || i < 1)) {
            throw new ApiException(422, "VALIDATION_ERROR", "product_ids : 1 à 100 identifiants positifs");
        }
        return service.availability(productIds.stream().distinct().toList());
    }

    @GetMapping("/inventory/movements")
    @PreAuthorize("hasAnyRole('admin','analyst','logistics','service_account')")
    public MovementPageResponse movements(@RequestParam(name = "product_id", required = false) Integer productId,
                                          @RequestParam(name = "warehouse_id", required = false) Long warehouseId,
                                          @RequestParam(defaultValue = "1") int page,
                                          @RequestParam(name = "page_size", defaultValue = "20") int pageSize) {
        if (page < 1 || pageSize < 1 || pageSize > 100) throw new ApiException(422, "VALIDATION_ERROR", "page ≥ 1 et 1 ≤ page_size ≤ 100");
        return service.movements(productId, warehouseId, page, pageSize);
    }

    @GetMapping("/inventory")
    @PreAuthorize("hasAnyRole('admin','catalog_manager','analyst','logistics','service_account')")
    public StockPageResponse stock(@RequestParam(name = "product_id", required = false) Integer productId,
                                   @RequestParam(name = "warehouse_id", required = false) Long warehouseId,
                                   @RequestParam(name = "low_only", defaultValue = "false") boolean lowOnly,
                                   @RequestParam(defaultValue = "1") int page,
                                   @RequestParam(name = "page_size", defaultValue = "20") int pageSize) {
        if (page < 1 || pageSize < 1 || pageSize > 100) throw new ApiException(422, "VALIDATION_ERROR", "page ≥ 1 et 1 ≤ page_size ≤ 100");
        return service.stock(productId, warehouseId, lowOnly, page, pageSize);
    }

    @PostMapping("/inventory")
    @PreAuthorize("hasAnyRole('admin','logistics','service_account')")
    public ResponseEntity<String> receive(@RequestHeader("Idempotency-Key") String key, @Valid @RequestBody ReceiptRequest in,
                                          @AuthenticationPrincipal Jwt jwt) {
        return idem.execute("POST /v1/inventory", jwt.getSubject(), key, in, () -> new Result<>(201, service.receive(in)));
    }

    @PutMapping("/inventory/{id}")
    @PreAuthorize("hasAnyRole('admin','logistics','service_account')")
    public StockLineResponse adjust(@PathVariable int id, @Valid @RequestBody StockAdjustmentRequest in) { return service.adjust(id, in); }

    @GetMapping("/inventory/reservations")
    @PreAuthorize("hasAnyRole('admin','analyst','logistics','service_account')")
    public List<ReservationResponse> reservations(@RequestParam(name = "order_id", required = false) Long orderId,
                                                  @RequestParam(required = false) String status) {
        return service.reservations(orderId, status);
    }

    @GetMapping("/inventory/reservations/{id}")
    @PreAuthorize("hasAnyRole('admin','analyst','logistics','service_account')")
    public ReservationResponse reservation(@PathVariable UUID id) { return service.reservation(id); }

    @PostMapping("/inventory/reservations")
    @PreAuthorize("hasAnyRole('admin','service_account')")
    public ResponseEntity<String> reserve(@RequestHeader("Idempotency-Key") String key, @Valid @RequestBody ReserveRequest in,
                                          @AuthenticationPrincipal Jwt jwt) {
        return idem.execute("POST /v1/inventory/reservations", jwt.getSubject(), key, in, () -> new Result<>(201, service.reserve(in, key)));
    }

    @PostMapping("/inventory/reservations/{id}/confirm")
    @PreAuthorize("hasAnyRole('admin','service_account')")
    public ReservationResponse confirm(@PathVariable UUID id) { return service.confirm(id); }

    @PostMapping("/inventory/reservations/{id}/release")
    @PreAuthorize("hasAnyRole('admin','service_account')")
    public ReservationResponse release(@PathVariable UUID id, @RequestBody(required = false) ReleaseRequest in) {
        return service.release(id, in == null ? null : in.reason());
    }

    @PostMapping("/inventory/reservations/{id}/consume")
    @PreAuthorize("hasAnyRole('admin','service_account')")
    public ReservationResponse consume(@PathVariable UUID id) { return service.consume(id); }
}
