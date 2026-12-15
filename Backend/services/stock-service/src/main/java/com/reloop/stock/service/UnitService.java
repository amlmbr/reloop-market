package com.reloop.stock.service;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import com.reloop.stock.dto.CreateUnitRequest;
import com.reloop.stock.dto.QualityCheckRequest;
import com.reloop.stock.dto.UnitDetailResponse;
import com.reloop.stock.dto.UnitInstallRequest;
import com.reloop.stock.dto.UnitPageResponse;
import com.reloop.stock.dto.UnitReserveRequest;
import com.reloop.stock.dto.UnitResponse;

/**
 * Traçabilité des exemplaires (extension A2). Chaque changement d'état écrit, dans la MÊME transaction : l'historique de l'exemplaire (append-only), l'événement
 * d'outbox et, quand le stock est concerné, le mouvement de stock. Le stock n'augmente qu'à la certification ; la réservation d'un exemplaire est une réservation
 * ordinaire (repair_id), donc soumise aux mêmes invariants.
 */
public interface UnitService {
    UnitResponse unit(UUID id);

    UnitPageResponse units(Integer productId, Long warehouseId, String status, int page, int pageSize);

    /** Exemplaires certifiés disponibles par produit (lecture groupée du contrat gRPC) : une entrée par produit demandé, vide s'il n'en a aucun. */
    Map<Integer, List<UnitResponse>> inStockByProduct(List<Integer> productIds);

    UnitDetailResponse detail(UUID id);

    UnitResponse receive(CreateUnitRequest in, String actor);

    UnitDetailResponse qualityCheck(UUID id, QualityCheckRequest in, String actor);

    /** Réserve l'exemplaire pour une réparation ; rejouable pour la MÊME réparation, refusé (409) pour une autre. */
    UnitResponse reserve(UUID id, UnitReserveRequest in, String idemKey, String actor);

    /** Libère l'exemplaire (annulation de la réparation) ; un exemplaire déjà libéré est renvoyé tel quel. */
    UnitResponse release(UUID id, String reason);

    UnitResponse install(UUID id, UnitInstallRequest in, String actor);
}
