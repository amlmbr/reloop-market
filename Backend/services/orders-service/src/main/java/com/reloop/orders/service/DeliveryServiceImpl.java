package com.reloop.orders.service;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import com.reloop.orders.dto.PositionRequest;
import com.reloop.orders.dto.TrackingResponse;
import com.reloop.orders.entity.CourierPosition;
import com.reloop.orders.repository.CourierPositionRepository;
import com.reloop.orders.repository.CustomerEmailRepository;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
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
import com.reloop.orders.entity.DeliveryIncident;
import com.reloop.orders.entity.Shipment;
import com.reloop.orders.mapper.DeliveryMapper;
import com.reloop.orders.repository.DeliveryIncidentRepository;
import com.reloop.orders.repository.ShipmentEventRepository;
import com.reloop.orders.repository.ShipmentLineRepository;
import com.reloop.orders.repository.CourierRepository;
import com.reloop.orders.repository.DeliveryRepository;
import com.reloop.orders.security.Caller;
import org.slf4j.MDC;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.transaction.annotation.Transactional;
import jakarta.persistence.criteria.Join;
import jakarta.persistence.criteria.JoinType;
import jakarta.persistence.criteria.Predicate;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Livraison : préparation, affectation des livreurs, mission du livreur, incidents, retours (ADR-031). Le serveur contrôle toutes les transitions (DeliveryStateMachine) et les droits :
 * un livreur ne voit et ne modifie que ses missions ; la logistique affecte et réaffecte ; l'analyse lit seulement. Chaque action est rejouable sans double effet : l'état déjà atteint
 * est renvoyé tel quel, et une clé d'idempotence facultative est mémorisée dans l'historique. La source de vérité du paiement reste le service Paiement (aucun rôle ici).
 */
@Service
@RequiredArgsConstructor
public class DeliveryServiceImpl implements DeliveryService {
    private static final List<String> ALREADY_PICKED_UP_STATES = List.of("PICKED_UP", "IN_DELIVERY", "FAILED_ATTEMPT", "RETURNING", "RETURNED", "DELIVERED");

    private final DeliveryRepository deliveries;
    private final ShipmentLineRepository lineRepository;
    private final ShipmentEventRepository events;
    private final DeliveryIncidentRepository incidents;
    private final CourierRepository couriers;
    private final OrderService orders;
    private final CustomerEmailRepository customerEmails;
    private final CourierPositionRepository positions;
    private final DeliveryMapper mapper;
    private final TransactionTemplate tx;

    // ---- identité et droits ------------------------------------------------------------------------------------------------------------
    /** Profil livreur rapproché de l'identité du jeton (issuer + sujet), vérifié côté serveur ; sans profil actif, aucune action de livreur. */
    private Courier me(Jwt jwt) {
        Courier c = couriers.findByIdentityIssuerAndIdentitySubject(String.valueOf(jwt.getIssuer()), jwt.getSubject())
                .orElseThrow(() -> new ApiException(403, "COURIER_NOT_LINKED", "aucun profil livreur n'est rapproché de ce compte"));
        if (!c.isActive()) throw new ApiException(403, "COURIER_INACTIVE", "ce profil livreur est désactivé");
        return c;
    }

    private static String roleOf(Jwt jwt) {
        return Caller.hasRole(jwt, "admin") ? "admin" : Caller.hasRole(jwt, "logistics") ? "logistics" : Caller.hasRole(jwt, "courier") ? "courier" : "staff";
    }

    private DeliveryResponse get(long id) {
        return deliveries.findResponse(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livraison introuvable"));
    }

    /** Verrouille la livraison (FOR UPDATE) pour la durée de la transaction, puis la relit en base : deux actions simultanées sur la même livraison se sérialisent. */
    private DeliveryResponse locked(long id) {
        deliveries.lock(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livraison introuvable"));
        return get(id);
    }

    /** Une livraison d'un autre livreur est « introuvable » pour ce livreur (404, pas 403). */
    private DeliveryResponse visible(long id, Jwt jwt) {
        DeliveryResponse d = get(id);
        if (!Caller.isStaff(jwt) && Caller.isCourier(jwt)) {
            Courier c = me(jwt);
            if (d.courierId() == null || d.courierId() != c.getId()) throw new ApiException(404, "NOT_FOUND", "livraison introuvable");
        }
        return d;
    }

    // ---- lectures ----------------------------------------------------------------------------------------------------------------------
    @Override
    @Transactional(readOnly = true)
    public DeliveryPageResponse list(Jwt jwt, String states, Long courierId, boolean unassigned, String q, int page, int pageSize) {
        Long forced = courierId;
        if (!Caller.isStaff(jwt) && Caller.isCourier(jwt)) forced = me(jwt).getId();
        List<String> st = states == null || states.isBlank() ? List.of() : List.of(states.split(","));
        for (String s : st) if (!DeliveryStateMachine.isKnown(s)) throw new ApiException(422, "VALIDATION_ERROR", "état de livraison inconnu : " + s);
        Specification<Shipment> spec = filter(st, forced, unassigned && forced == null, q);
        Page<Shipment> result = deliveries.findAll(spec, PageRequest.of(page - 1, pageSize, Sort.by(Sort.Order.desc("issuedAt"), Sort.Order.desc("id"))));
        // Les quantités de TOUTE la page en une requête (pas une requête par livraison).
        Map<Long, Integer> quantities = new HashMap<>();
        if (!result.isEmpty()) deliveries.quantitiesOf(result.getContent().stream().map(Shipment::getId).toList()).forEach(x -> quantities.put(x.getShipmentId(), (int) x.getQuantity()));
        List<DeliveryResponse> items = result.getContent().stream().map(s -> mapper.toResponse(s, quantities.getOrDefault(s.getId(), 0))).toList();
        return new DeliveryPageResponse(items, result.getTotalElements(), page, pageSize, forced == null ? counters() : Map.of());
    }

    /** Compteurs réels par état (tous les états sont présents, même à zéro). */
    private Map<String, Long> counters() {
        Map<String, Long> out = new LinkedHashMap<>();
        for (String s : DeliveryStateMachine.STATES) out.put(s, 0L);
        deliveries.countByState().forEach(c -> out.put(c.getStatus(), c.getTotal()));
        return out;
    }

    /** Filtres de la liste : états, livreur, « non affectées », recherche libre (ticket, société, ville, numéro de commande). Jointures chargées d'un coup (commande, client, livreur). */
    private static Specification<Shipment> filter(List<String> states, Long courierId, boolean unassigned, String q) {
        return (root, query, cb) -> {
            boolean content = query.getResultType() != Long.class && query.getResultType() != long.class;
            Join<Object, Object> order;
            Join<Object, Object> customer;
            Join<Object, Object> courier;
            if (content) {
                order = (Join<Object, Object>) (Join<?, ?>) root.fetch("order", JoinType.INNER);
                customer = (Join<Object, Object>) (Join<?, ?>) order.fetch("customer", JoinType.INNER);
                courier = (Join<Object, Object>) (Join<?, ?>) root.fetch("courier", JoinType.LEFT);
            } else {
                order = root.join("order", JoinType.INNER);
                customer = order.join("customer", JoinType.INNER);
                courier = root.join("courier", JoinType.LEFT);
            }
            List<Predicate> p = new ArrayList<>();
            if (!states.isEmpty()) p.add(root.get("status").in(states));
            if (courierId != null) p.add(cb.equal(courier.get("id"), courierId));
            if (unassigned) p.add(cb.and(cb.isNull(courier.get("id")), root.get("status").in("TICKET_ISSUED", "READY")));
            if (q != null && !q.isBlank()) {
                String text = q.strip();
                String like = "%" + text.toLowerCase() + "%";
                List<Predicate> any = new ArrayList<>(List.of(cb.like(cb.lower(root.get("ticketNumber")), like), cb.like(cb.lower(customer.get("companyName")), like),
                        cb.like(cb.lower(customer.get("city")), like)));
                // « numéro de commande exact » : la saisie doit être l'écriture décimale canonique d'un identifiant (comme order_id::text = ?)
                if (text.matches("[1-9][0-9]{0,17}")) any.add(cb.equal(order.get("id"), Long.parseLong(text)));
                p.add(cb.or(any.toArray(new Predicate[0])));
            }
            return cb.and(p.toArray(new Predicate[0]));
        };
    }

    @Override
    @Transactional(readOnly = true)
    public DeliveryDetailResponse detail(long id, Jwt jwt) {
        return detailOf(visible(id, jwt));
    }

    private DeliveryDetailResponse detailOf(DeliveryResponse d) {
        var proof = deliveries.findProof(d.id());
        boolean canCancel = DeliveryStateMachine.cancellable(d.status());
        String address = deliveries.findAddress(d.orderId()).map(mapper::addressLine).orElse(null);
        return new DeliveryDetailResponse(d, address, canCancel, proof.map(x -> x.getDeliveredTo()).orElse(null), proof.map(x -> x.getProofNote()).orElse(null),
                proof.map(x -> x.getReturnQc()).orElse(null), proof.map(x -> x.getReturnNote()).orElse(null), lineRepository.linesOf(d.id()),
                events.findByShipmentIdOrderByOccurredAtAscIdAsc(d.id()).stream().map(mapper::toEvent).toList(),
                incidents.findByShipmentIdOrderByCreatedAtAscIdAsc(d.id()).stream().map(mapper::toIncident).toList());
    }

    @Override
    @Transactional(readOnly = true)
    public SuggestionResponse suggest(long id) {
        DeliveryResponse d = get(id);
        if (!"READY".equals(d.status()) && !"TICKET_ISSUED".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "aucune proposition : la livraison est dans l'état " + d.status());
        List<CourierSuggestion.Candidate> cands = new ArrayList<>();
        List<Courier> all = couriers.findAll(Sort.by("id"));
        Map<Long, Integer> loads = new HashMap<>();
        if (!all.isEmpty()) deliveries.loadsOf(all.stream().map(Courier::getId).toList()).forEach(l -> loads.put(l.getCourierId(), (int) l.getTotal()));
        for (Courier c : all) cands.add(new CourierSuggestion.Candidate(c.getId(), c.getDisplayName(), c.getZones(), c.getCapacity(), loads.getOrDefault(c.getId(), 0), c.isActive(), c.isAvailable()));
        var r = CourierSuggestion.propose(d.zone(), cands);
        SuggestionResponse.Ranked best = r.best() == null ? null : toRanked(r.best());
        String note = "Règles simples : zone, disponibilité déclarée, capacité, charge. Aucun trajet optimal n'est calculé ; la logistique garde le choix final.";
        return new SuggestionResponse(best, r.ranking().stream().map(DeliveryServiceImpl::toRanked).toList(), r.excluded(), d.zone(), note);
    }

    private static SuggestionResponse.Ranked toRanked(CourierSuggestion.Ranked r) {
        return new SuggestionResponse.Ranked(r.courierId(), r.name(), r.load(), r.capacity(), r.reasons());
    }

    // ---- livreurs ----------------------------------------------------------------------------------------------------------------------
    @Override
    @Transactional(readOnly = true)
    public List<CourierResponse> courierList() {
        return couriers.findAllResponses();
    }

    @Override
    @Transactional
    public CourierResponse createCourier(CreateCourierRequest in, Jwt jwt) {
        String sub = in.identitySubject() == null || in.identitySubject().isBlank() ? null : in.identitySubject().strip();
        Courier courier = new Courier(sub == null ? null : String.valueOf(jwt.getIssuer()), sub, in.displayName().strip(), in.phone(),
                in.zones().stream().distinct().toList(), in.capacity() == null ? 5 : in.capacity());
        try {
            couriers.saveAndFlush(courier);   // l'INSERT part ici : la violation d'unicité de l'identité doit se produire dans ce bloc
        } catch (DataIntegrityViolationException e) {
            throw new ApiException(409, "COURIER_IDENTITY_TAKEN", "cette identité est déjà rapprochée d'un autre profil livreur");
        }
        return couriers.findResponse(courier.getId()).orElseThrow();
    }

    @Override
    @Transactional(readOnly = true)
    public CourierResponse meView(Jwt jwt) {
        return couriers.findResponse(me(jwt).getId()).orElseThrow();
    }

    @Override
    @Transactional
    public CourierResponse setAvailability(Jwt jwt, boolean available) {
        long id = me(jwt).getId();
        couriers.setAvailability(id, available);
        return couriers.findResponse(id).orElseThrow();
    }

    @Override
    @Transactional
    public CourierResponse setActive(long id, boolean active) {
        if (!couriers.existsById(id)) throw new ApiException(404, "NOT_FOUND", "livreur introuvable");
        couriers.setActive(id, active);
        return couriers.findResponse(id).orElseThrow();
    }

    // ---- actions de la logistique ------------------------------------------------------------------------------------------------------
    /** Évènement de livraison (ajout seulement) ; `INSERT … ON CONFLICT DO NOTHING` : une clé d'idempotence déjà jouée ne crée pas de second évènement. */
    private void append(long shipmentId, String type, String from, String to, String actor, String role, Long courierId, String reason, String key, String detailsJson,
                        String correlation) {
        events.append(shipmentId, type, from, to, actor, role, courierId, reason, key, detailsJson == null ? "{}" : detailsJson, correlation);
    }

    private static String clean(String s) {
        return s == null || s.isBlank() ? null : s.strip();
    }

    private boolean replay(long id, String key) {
        return key != null && events.existsByKey(id, key);
    }

    /** Livraison prête à partir : la commande doit être en préparation (PREPARING) et ne pas être en cours d'annulation. */
    @Override
    public DeliveryDetailResponse markReady(long id, Jwt jwt, String key) {
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = locked(id);
            if (replay(id, key) || "READY".equals(d.status())) return;
            if (!DeliveryStateMachine.canTransition(d.status(), "READY")) throw new ApiException(409, "INVALID_TRANSITION", "livraison " + d.status() + " : passage à READY interdit");
            if (!"PREPARING".equals(d.orderStatus())) throw new ApiException(409, "ORDER_NOT_PREPARED", "la commande doit être en préparation (statut actuel : " + d.orderStatus() + ")");
            if (deliveries.markReady(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer d'état");
            append(id, "READY", d.status(), "READY", jwt.getSubject(), roleOf(jwt), null, null, key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /** Affectation : une seule affectation gagne (verrou de la livraison, puis du livreur) ; hors zone ou hors disponibilité déclarée, un motif est exigé et conservé. */
    @Override
    public DeliveryDetailResponse assign(long id, AssignRequest in, Jwt jwt, String key) {
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = locked(id);
            if (replay(id, key)) return;
            if ("ASSIGNED".equals(d.status()) && d.courierId() != null && d.courierId().equals(in.courierId())) return;      // rejeu : même affectation
            if ("ASSIGNED".equals(d.status())) throw new ApiException(409, "ALREADY_ASSIGNED", "livraison déjà affectée : utilisez la réaffectation avec un motif");
            if (!"READY".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "affectation impossible dans l'état " + d.status() + " (la livraison doit être prête)");
            Courier c = lockCourierFor(in.courierId(), d, clean(in.reason()));
            if (deliveries.assign(id, c) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient d'être affectée");
            append(id, "ASSIGNED", "READY", "ASSIGNED", jwt.getSubject(), roleOf(jwt), c.getId(), clean(in.reason()), key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    @Override
    public DeliveryDetailResponse reassign(long id, AssignRequest in, Jwt jwt, String key) {
        String reason = clean(in.reason());
        if (reason == null) throw new ApiException(422, "REASON_REQUIRED", "une réaffectation exige un motif");
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = locked(id);
            if (replay(id, key)) return;
            if (!"ASSIGNED".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "réaffectation impossible dans l'état " + d.status());
            if (d.courierId() != null && d.courierId().equals(in.courierId())) return;                                          // rejeu : déjà chez ce livreur
            Courier c = lockCourierFor(in.courierId(), d, reason);
            if (deliveries.reassign(id, d.courierId(), c) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            append(id, "REASSIGNED", "ASSIGNED", "ASSIGNED", jwt.getSubject(), roleOf(jwt), c.getId(), reason, key, "{\"from_courier_id\":" + d.courierId() + "}", MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    @Override
    public DeliveryDetailResponse unassign(long id, String reasonIn, Jwt jwt, String key) {
        String reason = clean(reasonIn);
        if (reason == null) throw new ApiException(422, "REASON_REQUIRED", "retirer une affectation exige un motif");
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = locked(id);
            if (replay(id, key) || "READY".equals(d.status())) return;
            if (!"ASSIGNED".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "désaffectation impossible dans l'état " + d.status());
            if (deliveries.unassign(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            append(id, "UNASSIGNED", "ASSIGNED", "READY", jwt.getSubject(), roleOf(jwt), d.courierId(), reason, key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /** Verrouille le livreur et contrôle les règles dures (profil actif, capacité) ; zone et disponibilité sont des règles souples qui exigent un motif. */
    private Courier lockCourierFor(long courierId, DeliveryResponse d, String reason) {
        Courier c = couriers.lockById(courierId).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "livreur introuvable"));
        if (!c.isActive()) throw new ApiException(409, "COURIER_INACTIVE", "ce livreur est désactivé");
        if (deliveries.load(c.getId()) >= c.getCapacity()) throw new ApiException(409, "COURIER_AT_CAPACITY", "capacité atteinte (" + c.getCapacity() + " missions actives)");
        boolean outOfZone = d.zone() != null && !c.getZones().contains(d.zone());
        if ((outOfZone || !c.isAvailable()) && reason == null) {
            throw new ApiException(422, "REASON_REQUIRED", "affecter hors zone (" + d.zone() + ") ou hors disponibilité déclarée exige un motif");
        }
        return c;
    }

    @Override
    public DeliveryDetailResponse startReturn(long id, String reasonIn, Jwt jwt, String key) {
        String reason = clean(reasonIn);
        if (reason == null) throw new ApiException(422, "REASON_REQUIRED", "un retour exige un motif");
        tx.executeWithoutResult(st -> {
            DeliveryResponse d = locked(id);
            if (replay(id, key) || "RETURNING".equals(d.status())) return;
            if (!DeliveryStateMachine.canTransition(d.status(), "RETURNING")) throw new ApiException(409, "INVALID_TRANSITION", "retour impossible dans l'état " + d.status());
            if (deliveries.startReturn(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            append(id, "RETURN_STARTED", d.status(), "RETURNING", jwt.getSubject(), roleOf(jwt), d.courierId(), reason, key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /**
     * Réception d'un colis retourné et contrôle. La commande passe à RETURNED ; AUCUNE remise en stock automatique (le colis a été consommé à la prise en charge) :
     * un colis conforme (OK) devient candidat à une remise en stock par la réception de stock habituelle, un colis abîmé (DAMAGED) est écarté.
     */
    @Override
    public DeliveryDetailResponse receiveReturn(long id, ReceiveReturnRequest in, Jwt jwt, String key) {
        DeliveryResponse d0 = get(id);
        if ("RETURNED".equals(d0.status())) return detailOf(d0);
        if (!"RETURNING".equals(d0.status())) throw new ApiException(409, "INVALID_TRANSITION", "réception d'un retour impossible dans l'état " + d0.status());
        orders.advance(d0.orderId(), "RETURNED", jwt.getSubject(), () -> {
            if (deliveries.receiveReturn(id, in.qc(), clean(in.note())) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            append(id, "RETURNED", "RETURNING", "RETURNED", jwt.getSubject(), roleOf(jwt), d0.courierId(), clean(in.note()), key, "{\"qc\":\"" + in.qc() + "\"}", MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    // ---- actions du livreur : uniquement sur SES missions ------------------------------------------------------------------------------
    private DeliveryResponse mine(long id, Courier c) {
        DeliveryResponse d = get(id);
        if (d.courierId() == null || d.courierId() != c.getId()) throw new ApiException(404, "NOT_FOUND", "livraison introuvable");
        return d;
    }

    /** Prise en charge du colis : consomme le stock réservé (une seule fois) et interdit désormais l'annulation par le client. */
    @Override
    public DeliveryDetailResponse pickup(long id, Jwt jwt, String key) {
        Courier c = me(jwt);
        DeliveryResponse d = mine(id, c);
        if (!"ASSIGNED".equals(d.status())) {
            if (ALREADY_PICKED_UP_STATES.contains(d.status())) return detailOf(d);   // rejeu : déjà pris en charge
            throw new ApiException(409, "INVALID_TRANSITION", "prise en charge impossible dans l'état " + d.status());
        }
        orders.advance(d.orderId(), "SHIPPED", jwt.getSubject(), () -> {
            append(id, "PICKED_UP", "ASSIGNED", "PICKED_UP", jwt.getSubject(), "courier", c.getId(), null, key, null, MDC.get(CorrelationFilter.MDC_KEY));
            customerEmails.enqueue(d.orderId(), "PARCEL_PICKED_UP");
        });
        return detailOf(get(id));
    }

    /** Début de tournée, ou nouvelle tentative après un échec (3 tentatives au plus). */
    @Override
    public DeliveryDetailResponse start(long id, Jwt jwt, String key) {
        Courier c = me(jwt);
        tx.executeWithoutResult(st -> {
            mine(id, c);
            DeliveryResponse d = locked(id);
            if (replay(id, key) || "IN_DELIVERY".equals(d.status())) return;
            if (!DeliveryStateMachine.canTransition(d.status(), "IN_DELIVERY")) throw new ApiException(409, "INVALID_TRANSITION", "début de livraison impossible dans l'état " + d.status());
            if ("FAILED_ATTEMPT".equals(d.status()) && !DeliveryStateMachine.retryAllowed(d.attempts())) {
                throw new ApiException(409, "MAX_ATTEMPTS_REACHED", d.attempts() + " tentatives déjà échouées : la logistique doit décider du retour");
            }
            if (deliveries.startDelivery(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            append(id, "FAILED_ATTEMPT".equals(d.status()) ? "RETRY" : "IN_DELIVERY", d.status(), "IN_DELIVERY", jwt.getSubject(), "courier", c.getId(), null, key, null,
                    MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /** Confirmation de livraison : jamais plus que la quantité commandée ; livraison partielle refusée (déclarer un incident à la place). Rejouable. */
    @Override
    public DeliveryDetailResponse confirm(long id, ConfirmDeliveryRequest in, Jwt jwt, String key) {
        Courier c = me(jwt);
        DeliveryResponse d = mine(id, c);
        if ("DELIVERED".equals(d.status())) return detailOf(d);                                                                  // rejeu : déjà confirmée
        if (!"IN_DELIVERY".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "confirmation impossible dans l'état " + d.status());
        List<DeliveryDetailResponse.Line> lines = lineRepository.linesOf(id);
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
            for (var l : lines) lineRepository.deliver(id, l.orderItemId(), wanted.get(l.orderItemId()));
            deliveries.recordProof(id, by, note);
            positions.findById(id).ifPresent(positions::delete);        // le colis est remis : la position n'a plus de raison d'être gardée
            append(id, "DELIVERED", "IN_DELIVERY", "DELIVERED", jwt.getSubject(), "courier", c.getId(), note, key, null, MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    /** Incident : la tentative échoue (état FAILED_ATTEMPT) ; le client voit le type d'incident, pas l'identité du livreur. */
    @Override
    public DeliveryDetailResponse incident(long id, IncidentRequest in, Jwt jwt, String key) {
        Courier c = me(jwt);
        String note = clean(in.note());
        if ("OTHER".equals(in.kind()) && note == null) throw new ApiException(422, "VALIDATION_ERROR", "incident « autre » : précisez la note");
        tx.executeWithoutResult(st -> {
            mine(id, c);
            DeliveryResponse d = locked(id);
            if (replay(id, key) || "FAILED_ATTEMPT".equals(d.status())) return;
            if (!"IN_DELIVERY".equals(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "incident impossible dans l'état " + d.status());
            if (deliveries.failAttempt(id) != 1) throw new ApiException(409, "CONFLICT", "la livraison vient de changer");
            incidents.save(new DeliveryIncident(deliveries.getReferenceById(id), c.getId(), in.kind(), note, jwt.getSubject()));
            append(id, "FAILED_ATTEMPT", "IN_DELIVERY", "FAILED_ATTEMPT", jwt.getSubject(), "courier", c.getId(), note, key, "{\"kind\":\"" + in.kind() + "\"}", MDC.get(CorrelationFilter.MDC_KEY));
        });
        return detailOf(get(id));
    }

    // ---- suivi sur carte ---------------------------------------------------------------------------------------------------------------
    private static final List<String> ON_THE_WAY = List.of("PICKED_UP", "IN_DELIVERY");

    /** Vue du client (ou du personnel) : le droit d'accès est celui du détail de la commande (404 pour la commande d'un autre). */
    @Override
    @Transactional(readOnly = true)
    public TrackingResponse trackingByOrder(long orderId, Jwt jwt) {
        orders.detail(orderId, jwt);
        DeliveryResponse d = deliveries.findResponseByOrder(orderId).orElse(null);
        return d == null ? new TrackingResponse(orderId, null, null, null, null) : tracking(d);
    }

    @Override
    @Transactional(readOnly = true)
    public TrackingResponse trackingByMission(long id, Jwt jwt) {
        return tracking(visible(id, jwt));
    }

    @Override
    @Transactional
    public TrackingResponse reportPosition(long id, PositionRequest in, Jwt jwt) {
        DeliveryResponse d = mine(id, me(jwt));
        if (!ON_THE_WAY.contains(d.status())) throw new ApiException(409, "INVALID_TRANSITION", "position acceptée seulement pendant que le colis est chez le livreur (état " + d.status() + ")");
        positions.save(new CourierPosition(id, in.latitude(), in.longitude(), in.accuracyM(), Boolean.TRUE.equals(in.simulated()), OffsetDateTime.now(ZoneOffset.UTC)));
        return tracking(d);
    }

    private TrackingResponse tracking(DeliveryResponse d) {
        var destination = CityCoordinates.of(d.city()).map(c -> new TrackingResponse.Destination(d.city(), c[0], c[1], true)).orElse(null);
        var position = ON_THE_WAY.contains(d.status())
                ? positions.findById(d.id()).map(p -> new TrackingResponse.Position(p.getLatitude(), p.getLongitude(), p.getAccuracyM(), p.isSimulated(), p.getRecordedAt())).orElse(null)
                : null;
        return new TrackingResponse(d.orderId(), d.status(), ON_THE_WAY.contains(d.status()) ? d.courierName() : null, destination, position);
    }

}
