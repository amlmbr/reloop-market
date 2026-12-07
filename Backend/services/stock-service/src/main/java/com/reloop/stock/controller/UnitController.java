package com.reloop.stock.controller;

import java.util.Set;
import java.util.UUID;

import com.reloop.common.dto.Linked;
import com.reloop.common.exception.ApiException;
import com.reloop.common.service.IdempotencyService;
import com.reloop.common.service.IdempotencyService.Result;
import com.reloop.stock.dto.CreateUnitRequest;
import com.reloop.stock.dto.QualityCheckRequest;
import com.reloop.stock.dto.ReleaseRequest;
import com.reloop.stock.dto.UnitDetailResponse;
import com.reloop.stock.dto.UnitInstallRequest;
import com.reloop.stock.dto.UnitPageResponse;
import com.reloop.stock.dto.UnitReserveRequest;
import com.reloop.stock.dto.UnitResponse;
import com.reloop.stock.service.UnitService;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;

/** API REST /v1/inventory/units : exemplaires et traçabilité (extension A2). */
@RestController
@RequestMapping("/v1/inventory/units")
public class UnitController {
    private final UnitService units;
    private final IdempotencyService idem;

    public UnitController(UnitService units, IdempotencyService idem) {
        this.units = units;
        this.idem = idem;
    }

    private static String actor(Jwt jwt) {
        String name = jwt.getClaimAsString("preferred_username");
        return name == null || name.isBlank() ? jwt.getSubject() : name;
    }

    @GetMapping
    @PreAuthorize("hasAnyRole('admin','catalog_manager','analyst','logistics','service_account')")
    public UnitPageResponse units(@RequestParam(name = "product_id", required = false) Integer productId,
                                  @RequestParam(name = "warehouse_id", required = false) Long warehouseId,
                                  @RequestParam(required = false) String status,
                                  @RequestParam(defaultValue = "1") int page,
                                  @RequestParam(name = "page_size", defaultValue = "20") int pageSize) {
        if (page < 1 || pageSize < 1 || pageSize > 100) throw new ApiException(422, "VALIDATION_ERROR", "page ≥ 1 et 1 ≤ page_size ≤ 100");
        if (status != null && !Set.of("PENDING_QC", "IN_STOCK", "RESERVED", "INSTALLED", "REJECTED").contains(status)) {
            throw new ApiException(422, "VALIDATION_ERROR", "status : PENDING_QC, IN_STOCK, RESERVED, INSTALLED ou REJECTED");
        }
        return units.units(productId, warehouseId, status, page, pageSize);
    }

    @GetMapping("/{id}")
    @PreAuthorize("hasAnyRole('admin','catalog_manager','analyst','logistics','service_account')")
    public UnitDetailResponse unit(@PathVariable UUID id) { return units.detail(id); }

    @PostMapping
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public ResponseEntity<UnitResponse> receiveUnit(@Valid @RequestBody CreateUnitRequest in, @AuthenticationPrincipal Jwt jwt) {
        return Linked.created(units.receive(in, actor(jwt)));
    }

    @PostMapping("/{id}/quality-checks")
    @PreAuthorize("hasAnyRole('admin','logistics')")
    public ResponseEntity<?> qualityCheck(@PathVariable UUID id, @RequestHeader(name = "Idempotency-Key", required = false) String key,
                                          @Valid @RequestBody QualityCheckRequest in, @AuthenticationPrincipal Jwt jwt) {
        // Un contrôle s'AJOUTE à l'historique : avec une clé, un double envoi n'en enregistre qu'un.
        if (key == null) return Linked.created(units.qualityCheck(id, in, actor(jwt)));
        return idem.execute("POST /v1/inventory/units/" + id + "/quality-checks", jwt.getSubject(), key, in,
                () -> new Result<>(201, units.qualityCheck(id, in, actor(jwt))));
    }

    @PostMapping("/{id}/reserve")
    @PreAuthorize("hasAnyRole('admin','service_account')")
    public ResponseEntity<String> reserveUnit(@PathVariable UUID id, @RequestHeader("Idempotency-Key") String key, @Valid @RequestBody UnitReserveRequest in,
                                              @AuthenticationPrincipal Jwt jwt) {
        return idem.execute("POST /v1/inventory/units/" + id + "/reserve", jwt.getSubject(), key, in, () -> new Result<>(200, units.reserve(id, in, key, actor(jwt))));
    }

    @PostMapping("/{id}/release")
    @PreAuthorize("hasAnyRole('admin','service_account')")
    public UnitResponse releaseUnit(@PathVariable UUID id, @RequestBody(required = false) ReleaseRequest in) { return units.release(id, in == null ? null : in.reason()); }

    @PostMapping("/{id}/install")
    @PreAuthorize("hasAnyRole('admin','logistics','service_account')")
    public UnitResponse installUnit(@PathVariable UUID id, @Valid @RequestBody UnitInstallRequest in, @AuthenticationPrincipal Jwt jwt) { return units.install(id, in, actor(jwt)); }
}
