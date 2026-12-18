package com.reloop.orders.service;

import java.util.List;

import com.reloop.orders.dto.PositionRequest;
import com.reloop.orders.dto.TrackingResponse;
import com.reloop.orders.dto.AssignRequest;
import com.reloop.orders.dto.ConfirmDeliveryRequest;
import com.reloop.orders.dto.CourierResponse;
import com.reloop.orders.dto.CreateCourierRequest;
import com.reloop.orders.dto.DeliveryDetailResponse;
import com.reloop.orders.dto.DeliveryPageResponse;
import com.reloop.orders.dto.IncidentRequest;
import com.reloop.orders.dto.ReceiveReturnRequest;
import com.reloop.orders.dto.SuggestionResponse;
import org.springframework.security.oauth2.jwt.Jwt;

/**
 * Livraison : préparation, affectation des livreurs, mission du livreur, incidents, retours (ADR-031). Le serveur contrôle toutes les transitions (DeliveryStateMachine) et les
 * droits : un livreur ne voit et ne modifie que ses missions ; la logistique affecte et réaffecte ; l'analyse lit seulement. Chaque action est rejouable sans double effet :
 * l'état déjà atteint est renvoyé tel quel, et une clé d'idempotence facultative est mémorisée dans l'historique. La source de vérité du paiement reste le service Paiement.
 */
public interface DeliveryService {

    // ---- lectures ----------------------------------------------------------------------------------------------------------------
    DeliveryPageResponse list(Jwt jwt, String states, Long courierId, boolean unassigned, String q, int page, int pageSize);

    DeliveryDetailResponse detail(long id, Jwt jwt);

    /** Proposition d'affectation EXPLIQUÉE (règles simples : zone, disponibilité déclarée, capacité, charge) ; n'affecte rien. */
    SuggestionResponse suggest(long id);

    // ---- livreurs ----------------------------------------------------------------------------------------------------------------
    List<CourierResponse> courierList();

    CourierResponse createCourier(CreateCourierRequest in, Jwt jwt);

    CourierResponse meView(Jwt jwt);

    CourierResponse setAvailability(Jwt jwt, boolean available);

    CourierResponse setActive(long id, boolean active);

    // ---- actions de la logistique ------------------------------------------------------------------------------------------------
    DeliveryDetailResponse markReady(long id, Jwt jwt, String key);

    /** Affectation : une seule affectation gagne (verrou de la livraison, puis du livreur) ; hors zone ou hors disponibilité déclarée, un motif est exigé et conservé. */
    DeliveryDetailResponse assign(long id, AssignRequest in, Jwt jwt, String key);

    DeliveryDetailResponse reassign(long id, AssignRequest in, Jwt jwt, String key);

    DeliveryDetailResponse unassign(long id, String reason, Jwt jwt, String key);

    DeliveryDetailResponse startReturn(long id, String reason, Jwt jwt, String key);

    /** Réception d'un colis retourné et contrôle : la commande passe à RETURNED ; aucune remise en stock automatique. */
    DeliveryDetailResponse receiveReturn(long id, ReceiveReturnRequest in, Jwt jwt, String key);

    // ---- actions du livreur : uniquement sur SES missions ------------------------------------------------------------------------------
    /** Prise en charge du colis : consomme le stock réservé (une seule fois) et interdit désormais l'annulation par le client. */
    DeliveryDetailResponse pickup(long id, Jwt jwt, String key);

    /** Début de tournée, ou nouvelle tentative après un échec (3 tentatives au plus). */
    DeliveryDetailResponse start(long id, Jwt jwt, String key);

    /** Confirmation de livraison : jamais plus que la quantité commandée ; livraison partielle refusée (déclarer un incident). Rejouable. */
    DeliveryDetailResponse confirm(long id, ConfirmDeliveryRequest in, Jwt jwt, String key);

    /** Incident : la tentative échoue (FAILED_ATTEMPT) ; le client voit le type d'incident, pas l'identité du livreur. */
    DeliveryDetailResponse incident(long id, IncidentRequest in, Jwt jwt, String key);

    TrackingResponse trackingByOrder(long orderId, Jwt jwt);

    TrackingResponse trackingByMission(long id, Jwt jwt);

    TrackingResponse reportPosition(long id, PositionRequest in, Jwt jwt);
}
