package com.reloop.stock.grpc;

import java.time.Instant;
import java.util.List;
import java.util.function.Supplier;

import com.google.protobuf.Timestamp;
import com.reloop.stock.dto.AvailabilityResponse;
import com.reloop.stock.dto.UnitResponse;
import com.reloop.stock.service.InventoryService;
import com.reloop.stock.service.UnitService;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.grpc.stub.StreamObserver;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.stereotype.Component;

/**
 * Point d'entrée gRPC (contracts/proto/inventory/v1) : l'équivalent d'un contrôleur. Il valide la demande, appelle les MÊMES services métier
 * que le REST et traduit le résultat ; aucune règle de stock ni requête SQL ici. L'authentification est faite par {@link GrpcAuthInterceptor}.
 */
@Component
public class InventoryGrpcService extends InventoryAvailabilityGrpc.InventoryAvailabilityImplBase {
    private static final Logger log = LoggerFactory.getLogger(InventoryGrpcService.class);
    private static final int MAX_IDS = 100;

    private final InventoryService inventory;
    private final UnitService units;

    public InventoryGrpcService(InventoryService inventory, UnitService units) {
        this.inventory = inventory;
        this.units = units;
    }

    @Override
    public void batchGetAvailability(BatchGetAvailabilityRequest request, StreamObserver<BatchGetAvailabilityResponse> out) {
        respond(out, () -> {
            BatchGetAvailabilityResponse.Builder response = BatchGetAvailabilityResponse.newBuilder();
            for (AvailabilityResponse a : inventory.availability(checked(request.getProductIdsList()))) {
                response.addItems(Availability.newBuilder().setProductId(a.productId()).setQuantityAvailable(a.quantityAvailable())
                        .setStatus(AvailabilityStatus.valueOf(a.status())));
            }
            return response.build();
        });
    }

    @Override
    public void batchListCertifiedUnits(BatchListCertifiedUnitsRequest request, StreamObserver<BatchListCertifiedUnitsResponse> out) {
        respond(out, () -> {
            List<Integer> ids = checked(request.getProductIdsList());
            var byProduct = units.inStockByProduct(ids);
            BatchListCertifiedUnitsResponse.Builder response = BatchListCertifiedUnitsResponse.newBuilder();
            for (Integer id : ids) {
                ProductCertifiedUnits.Builder entry = ProductCertifiedUnits.newBuilder().setProductId(id);
                byProduct.getOrDefault(id, List.of()).forEach(u -> entry.addUnits(toMessage(u)));
                response.addItems(entry);
            }
            return response.build();
        });
    }

    private static CertifiedUnit toMessage(UnitResponse u) {
        CertifiedUnit.Builder unit = CertifiedUnit.newBuilder().setId(u.id().toString()).setProductId(u.productId()).setWarehouseId(u.warehouseId())
                .setSerialNumber(u.serialNumber()).setGrade(u.grade() == null ? "" : u.grade());
        if (u.certifiedAt() != null) {
            Instant at = u.certifiedAt().toInstant();
            unit.setCertifiedAt(Timestamp.newBuilder().setSeconds(at.getEpochSecond()).setNanos(at.getNano()));
        }
        return unit.build();
    }

    private static List<Integer> checked(List<Integer> ids) {
        if (ids.isEmpty() || ids.size() > MAX_IDS || ids.stream().anyMatch(id -> id <= 0)) {
            throw Status.INVALID_ARGUMENT.withDescription("product_ids : 1 à " + MAX_IDS + " identifiants positifs").asRuntimeException();
        }
        return ids;
    }

    private static <T> void respond(StreamObserver<T> out, Supplier<T> work) {
        T response;
        try {
            response = work.get();
        } catch (StatusRuntimeException e) {
            out.onError(e);
            return;
        } catch (DataAccessException e) {
            log.error("gRPC : base de données indisponible", e);
            out.onError(Status.UNAVAILABLE.withDescription("base de données indisponible").asRuntimeException());
            return;
        } catch (RuntimeException e) {
            log.error("gRPC : erreur interne", e);
            out.onError(Status.INTERNAL.withDescription("erreur interne").asRuntimeException());
            return;
        }
        out.onNext(response);
        out.onCompleted();
    }
}
