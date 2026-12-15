package com.reloop.orders.mapper;

import java.util.Map;

import com.reloop.orders.dto.DeliveryDetailResponse;
import com.reloop.orders.dto.DeliveryResponse;
import com.reloop.orders.dto.ShipmentResponse.TrackingEvent;
import com.reloop.orders.entity.DeliveryIncident;
import com.reloop.orders.entity.Shipment;
import com.reloop.orders.entity.ShipmentEvent;
import com.reloop.orders.repository.DeliveryRepository.Address;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** Envoi, évènements et incidents (entités) -> objets d'API de la livraison. */
@Component
@RequiredArgsConstructor
public class DeliveryMapper {
    private final JsonMapper json;

    /** Liste paginée : l'envoi est chargé avec sa commande, son client et son livreur (une requête) ; `totalQuantity` vient d'une requête groupée. */
    public DeliveryResponse toResponse(Shipment s, int totalQuantity) {
        var order = s.getOrder();
        var customer = order.getCustomer();
        var courier = s.getCourier();
        String postal = customer.getPostalCode();
        return new DeliveryResponse(s.getId(), order.getId(), s.getTicketNumber(), s.getStatus(), order.getStatus(), courier == null ? null : courier.getId(),
                courier == null ? null : courier.getDisplayName(), customer.getCompanyName(), customer.getCity(), postal, postal == null ? null : postal.substring(0, Math.min(2, postal.length())),
                totalQuantity, s.getAttempts(), s.getIssuedAt(), s.getReadyAt(), s.getAssignedAt(), s.getPickedUpAt(), s.getInDeliveryAt(), s.getDeliveredAt(), s.getVersion());
    }

    /**
     * Adresse sur une ligne : mêmes règles que concat_ws(', ', nullif(adresse, ''), nullif(concat_ws(' ', code postal, ville), ''), pays) : les valeurs NULL sont
     * ignorées, une chaîne vide ne l'est pas dans « code postal ville » mais rend ce segment vide donc absent.
     */
    public String addressLine(Address a) {
        StringBuilder out = new StringBuilder();
        append(out, a.getAddressLine1() == null || a.getAddressLine1().isEmpty() ? null : a.getAddressLine1());
        String postalAndCity = joinNonNull(" ", a.getPostalCode(), a.getCity());
        append(out, postalAndCity == null || postalAndCity.isEmpty() ? null : postalAndCity);
        append(out, a.getCountryCode());
        return out.toString();
    }

    private static void append(StringBuilder out, String part) {
        if (part == null) return;
        if (out.length() > 0) out.append(", ");
        out.append(part);
    }

    private static String joinNonNull(String sep, String... parts) {
        StringBuilder out = null;
        for (String p : parts) {
            if (p == null) continue;
            if (out == null) out = new StringBuilder(p); else out.append(sep).append(p);
        }
        return out == null ? "" : out.toString();
    }

    public DeliveryDetailResponse.Event toEvent(ShipmentEvent e) {
        return new DeliveryDetailResponse.Event(e.getId(), e.getEventType(), e.getFromStatus(), e.getToStatus(), e.getActor(), e.getActorRole(), e.getCourierId(), e.getReason(),
                e.getOccurredAt());
    }

    public DeliveryDetailResponse.Incident toIncident(DeliveryIncident i) {
        return new DeliveryDetailResponse.Incident(i.getId(), i.getKind(), i.getNote(), i.getReportedBy(), i.getCreatedAt());
    }

    /** Étape visible du CLIENT : le type d'une tentative échouée (`details.kind`) mais jamais l'identité du livreur. */
    public TrackingEvent toTracking(ShipmentEvent e) {
        return new TrackingEvent(e.getEventType(), e.getOccurredAt(), kindOf(e.getDetails()));
    }

    private String kindOf(String detailsJson) {
        if (detailsJson == null || detailsJson.isBlank()) return null;
        JsonNode kind = json.readTree(detailsJson).path("kind");
        return kind.isMissingNode() || kind.isNull() ? null : kind.asText();
    }

    /** Détails d'un évènement : un objet JSON simple fabriqué à partir de valeurs contrôlées (jamais de saisie libre). */
    public String details(Map<String, Object> details) {
        return json.writeValueAsString(details);
    }
}
