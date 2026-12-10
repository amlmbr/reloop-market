package com.reloop.orders.service;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import com.reloop.common.config.CorrelationFilter;
import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.AssignRequest;
import com.reloop.orders.dto.ConfirmDeliveryRequest;
import com.reloop.orders.dto.CourierResponse;
import com.reloop.orders.dto.CreateCourierRequest;
import com.reloop.orders.dto.DeliveryDetailResponse;
import com.reloop.orders.dto.DeliveryPageResponse;
import com.reloop.orders.dto.DeliveryResponse;
import com.reloop.orders.dto.IncidentRequest;
import com.reloop.orders.dto.ReceiveReturnRequest;
import com.reloop.orders.dto.SuggestionResponse;
import com.reloop.orders.entity.Courier;
import com.reloop.orders.repository.CourierRepository;
import com.reloop.orders.repository.DeliveryRepository;
import com.reloop.orders.security.Caller;
import org.slf4j.MDC;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Livraison : préparation, affectation des livreurs, mission du livreur, incidents, retours (ADR-031). Le serveur contrôle toutes les transitions (DeliveryStateMachine) et les droits :
 * un livreur ne voit et ne modifie que ses missions ; la logistique affecte et réaffecte ; l'analyse lit seulement. Chaque action est rejouable sans double effet : l'état déjà atteint
 * est renvoyé tel quel, et une clé d'idempotence facultative est mémorisée dans l'historique. La source de vérité du paiement reste le service Paiement (aucun rôle ici).
 */
@Service
public class DeliveryService {
    private final DeliveryRepository deliveries;
    private final CourierRepository couriers;
    private final OrderService orders;
    private final TransactionTemplate tx;

    public DeliveryService(DeliveryRepository deliveries, CourierRepository couriers, OrderService orders, TransactionTemplate tx) {
        this.deliveries = deliveries;
        this.couriers = couriers;
        this.orders = orders;
        this.tx = tx;
    }

    // ---- identité et droits ------------------------------------------------------------------------------------------------------------
    /** Profil livreur rapproché de l'identité du jeton (issuer + sujet), vérifié côté serveur ; sans profil actif, aucune action de livreur. */
    private Courier me(Jwt jwt) {
        Courier c = couriers.findByIdentity(String.valueOf(jwt.getIssuer()), jwt.getSubject())
                .orElseThrow(() -> new ApiException(403, "COURIER_NOT_LINKED", "aucun profil livreur n'est rapproché de ce compte"));
        if (!c.active()) throw new ApiException(403, "COURIER_INACTIVE", "ce profil livreur est désactivé");
        return c;
    }

    private static String roleOf(Jwt jwt) {
        return Caller.hasRole(jwt, "admin") ? "admin" : Caller.hasRole(jwt, "logistics") ? "logistics" : Caller.hasRole(jwt, "courier") ? "courier" : "staff";
    }

    private DeliveryResponse get(long id) {
        return deliveries.find(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livraison introuvable"));
    }

    /** Une livraison d'un autre livreur est « introuvable » pour ce livreur (404, pas 403). */
    private DeliveryResponse visible(long id, Jwt jwt) {
        DeliveryResponse d = get(id);
        if (!Caller.isStaff(jwt) && Caller.isCourier(jwt)) {
            Courier c = me(jwt);
            if (d.courierId() == null || d.courierId() != c.id()) throw new ApiException(404, "NOT_FOUND", "livraison introuvable");
        }
        return d;
    }

    // ---- lectures ----------------------------------------------------------------------------------------------------------------------
    public DeliveryPageResponse list(Jwt jwt, String states, Long courierId, boolean unassigned, String q, int page, int pageSize) {
        Long forced = courierId;
        if (!Caller.isStaff(jwt) && Caller.isCourier(jwt)) forced = me(jwt).id();
        List<String> st = states == null || states.isBlank() ? List.of() : List.of(states.split(","));
        for (String s : st) if (!DeliveryStateMachine.isKnown(s)) throw new ApiException(422, "VALIDATION_ERROR", "état de livraison inconnu : " + s);
        var f = new DeliveryRepository.Filter(st, forced, unassigned && forced == null, q);
        return new DeliveryPageResponse(deliveries.page(f, page, pageSize), deliveries.count(f), page, pageSize, forced == null ? deliveries.counters() : Map.of());
    }

    public DeliveryDetailResponse detail(long id, Jwt jwt) {
        return detailOf(visible(id, jwt));
    }

    private DeliveryDetailResponse detailOf(DeliveryResponse d) {
        String[] proof = deliveries.proof(d.id()).orElse(new String[4]);
        boolean canCancel = DeliveryStateMachine.cancellable(d.status());
        return new DeliveryDetailResponse(d, deliveries.addressLine(d.orderId()), canCancel, proof[0], proof[1], proof[2], proof[3], deliveries.lines(d.id()), deliveries.events(d.id()),
                deliveries.incidents(d.id()));
    }

    public SuggestionResponse suggest(long id) {
        DeliveryResponse d = get(id);
        if (!"READY".equals(d.status()) && !"TICKET_ISSUED".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "aucune proposition : la livraison est dans l'état " + d.status());
        List<CourierSuggestion.Candidate> cands = new ArrayList<>();
        for (Courier c : couriers.list()) cands.add(new CourierSuggestion.Candidate(c.id(), c.displayName(), c.zones(), c.capacity(), couriers.load(c.id()), c.active(), c.available()));
        var r = CourierSuggestion.propose(d.zone(), cands);
        SuggestionResponse.Ranked best = r.best() == null ? null : toRanked(r.best());
        String note = "Règles simples : zone, disponibilité déclarée, capacité, charge. Aucun trajet optimal n'est calculé ; la logistique garde le choix final.";
        return new SuggestionResponse(best, r.ranking().stream().map(DeliveryService::toRanked).toList(), r.excluded(), d.zone(), note);
    }

    private static SuggestionResponse.Ranked toRanked(CourierSuggestion.Ranked r) {
        return new SuggestionResponse.Ranked(r.courierId(), r.name(), r.load(), r.capacity(), r.reasons());
    }

    // ---- livreurs ----------------------------------------------------------------------------------------------------------------------
    private CourierResponse view(Courier c) {
        return new CourierResponse(c.id(), c.displayName(), c.phone(), c.zones(), c.capacity(), c.active(), c.available(), couriers.load(c.id()), c.identitySubject() != null, c.version(), c.updatedAt());
    }

    public List<CourierResponse> courierList() {
        return couriers.list().stream().map(this::view).toList();
    }

    public CourierResponse createCourier(CreateCourierRequest in, Jwt jwt) {
        String literal = "{" + String.join(",", in.zones().stream().distinct().toList()) + "}";
        String sub = in.identitySubject() == null || in.identitySubject().isBlank() ? null : in.identitySubject().strip();
        try {
            long id = couriers.insert(sub == null ? null : String.valueOf(jwt.getIssuer()), sub, in.displayName().strip(), in.phone(), literal, in.capacity() == null ? 5 : in.capacity());
            return view(couriers.find(id).orElseThrow());
        } catch (DuplicateKeyException e) {
            throw new ApiException(409, "COURIER_IDENTITY_TAKEN", "cette identité est déjà rapprochée d'un autre profil livreur");
        }
    }

    public CourierResponse meView(Jwt jwt) {
        return view(me(jwt));
    }

    public CourierResponse setAvailability(Jwt jwt, boolean available) {
        Courier c = me(jwt);
        couriers.setAvailability(c.id(), available);
        return view(couriers.find(c.id()).orElseThrow());
    }

    public CourierResponse setActive(long id, boolean active) {
        couriers.find(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livreur introuvable"));
        couriers.setActive(id, active);
        return view(couriers.find(id).orElseThrow());
    }

    // ---- actions de la logistique ------------------------------------------------------------------------------------------------------
    private static String clean(String s) {
        return s == null || s.isBlank() ? null : s.strip();
    }

    private static boolean replay(DeliveryRepository r, long id, String key) {
        return key != null && r.eventKeyUsed(id, key);
    }

    /** Livraison prête à partir : la commande doit être en préparation (PREPARING) et ne pas être en cours d'annulation. */
    public DeliveryDetailResponse markReady(long id, Jwt jwt, String key) {
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = deliveries.findForUpdate(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livraison introuvable"));
            if (replay(deliveries, id, key) || "READY".equals(d.status())) return;
            if (!DeliveryStateMachine.canTransition(d.status(), "READY")) throw new ApiException(409, "INVALID_TRANSITION", "livraison " + d.status() + " : passage à READY interdit");
            if (!"PREPARING".equals(d.orderStatus())) throw new ApiException(409, "ORDER_NOT_PREPARED", "la commande doit être en préparation (statut actuel : " + d.orderStatus() + ")");
            if (deliveries.markReady(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer d'état");
            deliveries.event(id, "READY", d.status(), "READY", jwt.getSubject(), roleOf(jwt), null, null, key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /** Affectation : une seule affectation gagne (verrou de la livraison, puis du livreur) ; hors zone ou hors disponibilité déclarée, un motif est exigé et conservé. */
    public DeliveryDetailResponse assign(long id, AssignRequest in, Jwt jwt, String key) {
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = deliveries.findForUpdate(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livraison introuvable"));
            if (replay(deliveries, id, key)) return;
            if ("ASSIGNED".equals(d.status()) && d.courierId() != null && d.courierId().equals(in.courierId())) return;      // rejeu : même affectation
            if ("ASSIGNED".equals(d.status())) throw new ApiException(409, "ALREADY_ASSIGNED", "livraison déjà affectée : utilisez la réaffectation avec un motif");
            if (!"READY".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "affectation impossible dans l'état " + d.status() + " (la livraison doit être prête)");
            Courier c = lockCourierFor(in.courierId(), d, clean(in.reason()));
            if (deliveries.assign(id, c.id()) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient d'être affectée");
            deliveries.event(id, "ASSIGNED", "READY", "ASSIGNED", jwt.getSubject(), roleOf(jwt), c.id(), clean(in.reason()), key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    public DeliveryDetailResponse reassign(long id, AssignRequest in, Jwt jwt, String key) {
        String reason = clean(in.reason());
        if (reason == null) throw new ApiException(422, "REASON_REQUIRED", "une réaffectation exige un motif");
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = deliveries.findForUpdate(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livraison introuvable"));
            if (replay(deliveries, id, key)) return;
            if (!"ASSIGNED".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "réaffectation impossible dans l'état " + d.status());
            if (d.courierId() != null && d.courierId().equals(in.courierId())) return;                                          // rejeu : déjà chez ce livreur
            Courier c = lockCourierFor(in.courierId(), d, reason);
            if (deliveries.reassign(id, d.courierId(), c.id()) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            deliveries.event(id, "REASSIGNED", "ASSIGNED", "ASSIGNED", jwt.getSubject(), roleOf(jwt), c.id(), reason, key, "{\"from_courier_id\":" + d.courierId() + "}", MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    public DeliveryDetailResponse unassign(long id, String reasonIn, Jwt jwt, String key) {
        String reason = clean(reasonIn);
        if (reason == null) throw new ApiException(422, "REASON_REQUIRED", "retirer une affectation exige un motif");
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = deliveries.findForUpdate(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livraison introuvable"));
            if (replay(deliveries, id, key) || "READY".equals(d.status())) return;
            if (!"ASSIGNED".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "désaffectation impossible dans l'état " + d.status());
            if (deliveries.unassign(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            deliveries.event(id, "UNASSIGNED", "ASSIGNED", "READY", jwt.getSubject(), roleOf(jwt), d.courierId(), reason, key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /** Verrouille le livreur et contrôle les règles dures (profil actif, capacité) ; zone et disponibilité sont des règles souples qui exigent un motif. */
    private Courier lockCourierFor(long courierId, DeliveryResponse d, String reason) {
        Courier c = couriers.findForUpdate(courierId).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livreur introuvable"));
        if (!c.active()) throw new ApiException(409, "COURIER_INACTIVE", "ce livreur est désactivé");
        if (couriers.load(c.id()) >= c.capacity()) throw new ApiException(409, "COURIER_AT_CAPACITY", "capacité atteinte (" + c.capacity() + " missions actives)");
        boolean outOfZone = d.zone() != null && !c.zones().contains(d.zone());
        if ((outOfZone || !c.available()) && reason == null) {
            throw new ApiException(422, "REASON_REQUIRED", "affecter hors zone (" + d.zone() + ") ou hors disponibilité déclarée exige un motif");
        }
        return c;
    }

    public DeliveryDetailResponse startReturn(long id, String reasonIn, Jwt jwt, String key) {
        String reason = clean(reasonIn);
        if (reason == null) throw new ApiException(422, "REASON_REQUIRED", "un retour exige un motif");
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = deliveries.findForUpdate(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livraison introuvable"));
            if (replay(deliveries, id, key) || "RETURNING".equals(d.status())) return;
            if (!DeliveryStateMachine.canTransition(d.status(), "RETURNING")) throw new ApiException(409, "INVALID_TRANSITION", "retour impossible dans l'état " + d.status());
            if (deliveries.startReturn(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            deliveries.event(id, "RETURN_STARTED", d.status(), "RETURNING", jwt.getSubject(), roleOf(jwt), d.courierId(), reason, key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /**
     * Réception d'un colis retourné et contrôle. La commande passe à RETURNED ; AUCUNE remise en stock automatique (le colis a été consommé à la prise en charge) :
     * un colis conforme (OK) devient candidat à une remise en stock par la réception de stock habituelle, un colis abîmé (DAMAGED) est écarté.
     */
    public DeliveryDetailResponse receiveReturn(long id, ReceiveReturnRequest in, Jwt jwt, String key) {
        DeliveryResponse d0 = get(id);
        if ("RETURNED".equals(d0.status())) return detailOf(d0);
        if (!"RETURNING".equals(d0.status())) throw new ApiException(409, "INVALID_TRANSITION", "réception d'un retour impossible dans l'état " + d0.status());
        orders.advance(d0.orderId(), "RETURNED", jwt.getSubject(), () -> {
            if (deliveries.receiveReturn(id, in.qc(), clean(in.note())) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            deliveries.event(id, "RETURNED", "RETURNING", "RETURNED", jwt.getSubject(), roleOf(jwt), d0.courierId(), clean(in.note()), key, "{\"qc\":\"" + in.qc() + "\"}", MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    // ---- actions du livreur : uniquement sur SES missions ------------------------------------------------------------------------------
    private DeliveryResponse mine(long id, Courier c) {
        DeliveryResponse d = get(id);
        if (d.courierId() == null || d.courierId() != c.id()) throw new ApiException(404, "NOT_FOUND", "livraison introuvable");
        return d;
    }

    /** Prise en charge du colis : consomme le stock réservé (une seule fois) et interdit désormais l'annulation par le client. */
    public DeliveryDetailResponse pickup(long id, Jwt jwt, String key) {
        Courier c = me(jwt);
        DeliveryResponse d = mine(id, c);
        if (!"ASSIGNED".equals(d.status())) {
            if (List.of("PICKED_UP", "IN_DELIVERY", "FAILED_ATTEMPT", "RETURNING", "RETURNED", "DELIVERED").contains(d.status())) return detailOf(d);   // rejeu : déjà pris en charge
            throw new ApiException(409, "INVALID_TRANSITION", "prise en charge impossible dans l'état " + d.status());
        }
        orders.advance(d.orderId(), "SHIPPED", jwt.getSubject(), () ->
                deliveries.event(id, "PICKED_UP", "ASSIGNED", "PICKED_UP", jwt.getSubject(), "courier", c.id(), null, key, null, MDC.get(CorrelationFilter.MDC_KEY)));
        return detailOf(get(id));
    }

    /** Début de tournée, ou nouvelle tentative après un échec (3 tentatives au plus). */
    public DeliveryDetailResponse start(long id, Jwt jwt, String key) {
        Courier c = me(jwt);
        tx.executeWithoutResult(st -> {
            mine(id, c);
            DeliveryResponse d = deliveries.findForUpdate(id).orElseThrow();
            if (replay(deliveries, id, key) || "IN_DELIVERY".equals(d.status())) return;
            if (!DeliveryStateMachine.canTransition(d.status(), "IN_DELIVERY")) throw new ApiException(409, "INVALID_TRANSITION", "début de livraison impossible dans l'état " + d.status());
            if ("FAILED_ATTEMPT".equals(d.status()) && !DeliveryStateMachine.retryAllowed(d.attempts())) {
                throw new ApiException(409, "MAX_ATTEMPTS_REACHED", d.attempts() + " tentatives déjà échouées : la logistique doit décider du retour");
            }
            if (deliveries.startDelivery(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            deliveries.event(id, "FAILED_ATTEMPT".equals(d.status()) ? "RETRY" : "IN_DELIVERY", d.status(), "IN_DELIVERY", jwt.getSubject(), "courier", c.id(), null, key, null,
                    MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /** Confirmation de livraison : jamais plus que la quantité commandée ; livraison partielle refusée (déclarer un incident à la place). Rejouable. */
    public DeliveryDetailResponse confirm(long id, ConfirmDeliveryRequest in, Jwt jwt, String key) {
        Courier c = me(jwt);
        DeliveryResponse d = mine(id, c);
        if ("DELIVERED".equals(d.status())) return detailOf(d);                                                                  // rejeu : déjà confirmée
        if (!"IN_DELIVERY".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "confirmation impossible dans l'état " + d.status());
        List<DeliveryDetailResponse.Line> lines = deliveries.lines(id);
        Map<Long, Integer> wanted = new HashMap<>();
        for (var l : lines) wanted.put(l.orderItemId(), l.quantity());
        if (in != null && in.lines() != null) {
            for (var l : in.lines()) {
                var line = lines.stream().filter(x -> x.orderItemId() == l.orderItemId()).findFirst()
                        .orElseThrow(() -> new ApiException(422, "VALIDATION_ERROR", "ligne " + l.orderItemId() + " absente de cette livraison"));
                if (l.deliveredQuantity() > line.quantity()) throw new ApiException(422, "QUANTITY_EXCEEDS_ORDERED", "quantité livrée " + l.deliveredQuantity() + " supérieure à la quantité commandée " + line.quantity());
                wanted.put(l.orderItemId(), l.deliveredQuantity());
            }
        }
        for (var l : lines) {
            if (wanted.get(l.orderItemId()) != l.quantity()) throw new ApiException(422, "PARTIAL_DELIVERY", "livraison partielle : signalez un incident plutôt qu'une confirmation");
        }
        String by = in == null ? null : clean(in.receivedBy());
        String note = in == null ? null : clean(in.note());
        orders.advance(d.orderId(), "DELIVERED", jwt.getSubject(), () -> {
            for (var l : lines) deliveries.deliverLine(id, l.orderItemId(), wanted.get(l.orderItemId()));
            deliveries.recordProof(id, by, note);
            deliveries.event(id, "DELIVERED", "IN_DELIVERY", "DELIVERED", jwt.getSubject(), "courier", c.id(), note, key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /** Incident : la tentative échoue (état FAILED_ATTEMPT) ; le client voit le type d'incident, pas l'identité du livreur. */
    public DeliveryDetailResponse incident(long id, IncidentRequest in, Jwt jwt, String key) {
        Courier c = me(jwt);
        String note = clean(in.note());
        if ("OTHER".equals(in.kind()) && note == null) throw new ApiException(422, "VALIDATION_ERROR", "incident « autre » : précisez la note");
        tx.executeWithoutResult(st -> {
            mine(id, c);
            DeliveryResponse d = deliveries.findForUpdate(id).orElseThrow();
            if (replay(deliveries, id, key) || "FAILED_ATTEMPT".equals(d.status())) return;
            if (!"IN_DELIVERY".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "incident impossible dans l'état " + d.status());
            if (deliveries.failAttempt(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            deliveries.incident(id, c.id(), in.kind(), note, jwt.getSubject());
            deliveries.event(id, "FAILED_ATTEMPT", "IN_DELIVERY", "FAILED_ATTEMPT", jwt.getSubject(), "courier", c.id(), note, key, "{\"kind\":\"" + in.kind() + "\"}", MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

}
