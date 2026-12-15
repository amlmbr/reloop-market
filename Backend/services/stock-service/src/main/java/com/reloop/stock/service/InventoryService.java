package com.reloop.stock.service;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

import com.reloop.stock.dto.AvailabilityResponse;
import com.reloop.stock.dto.MovementPageResponse;
import com.reloop.stock.dto.MovementResponse;
import com.reloop.stock.dto.ReceiptRequest;
import com.reloop.stock.dto.ReservationResponse;
import com.reloop.stock.dto.ReserveRequest;
import com.reloop.stock.dto.StockAdjustmentRequest;
import com.reloop.stock.dto.StockLineResponse;
import com.reloop.stock.dto.StockPageResponse;
import com.reloop.stock.dto.WarehouseResponse;

/**
 * Règles du stock. Disponible = quantity_on_hand − quantity_reserved (jamais stocké) ; les mouvements sont des DELTAS. Chaque méthode modifiante est UNE transaction
 * locale (stock, réservation, mouvement et événement d'outbox ensemble) ; la saga de commande (orders-service) reste responsable des compensations entre services.
 */
public interface InventoryService {

    // ---- lecture ----------------------------------------------------------------------------------------------
    List<WarehouseResponse> warehouses();

    StockPageResponse stock(Integer productId, Long warehouseId, boolean lowOnly, int page, int pageSize);

    /** Disponible agrégé par référence (Σ physique − réservé). IN_STOCK > 5, LOW de 1 à 5, OUT_OF_STOCK à 0 ; référence inconnue du stock = OUT_OF_STOCK. */
    List<AvailabilityResponse> availability(List<Integer> productIds);

    MovementPageResponse movements(Integer productId, Long warehouseId, int page, int pageSize);

    /** Un paquet du flux de mouvements (gRPC), du plus ancien au plus récent, après le curseur (date, identifiant). */
    List<MovementResponse> movementsAfter(OffsetDateTime afterAt, long afterId, OffsetDateTime until, String movementType, int limit);

    StockLineResponse stockLine(int productId, long warehouseId);

    List<ReservationResponse> reservations(Long orderId, String status);

    ReservationResponse reservation(UUID id);

    // ---- écriture ---------------------------------------------------------------------------------------------
    /** Réception d'une quantité (crée la ligne si besoin) ; 409 si la capacité de l'entrepôt serait dépassée. */
    StockLineResponse receive(ReceiptRequest in);

    StockLineResponse adjust(int productId, StockAdjustmentRequest in);

    /** Réservation atomique par commande : jamais au-delà du disponible, jamais deux réservations retenues pour la même commande. */
    ReservationResponse reserve(ReserveRequest in, String idemKey);

    ReservationResponse confirm(UUID id);

    /** Libération (compensation) : le stock n'est rendu qu'UNE fois, même si l'appel est rejoué. */
    ReservationResponse release(UUID id, String reason);

    /** Expédition : sort la quantité du physique et du réservé, une seule fois. */
    ReservationResponse consume(UUID id);

    /** Balayeur : les réservations ACTIVE échues passent à EXPIRED et rendent leur stock (une seule fois) ; renvoie leur nombre. */
    int expireDue();
}
