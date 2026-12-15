package com.reloop.orders.service;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.OfferRequest;
import com.reloop.orders.dto.OfferResponse;
import com.reloop.orders.dto.OrderLineRequest;
import com.reloop.orders.dto.PublishOffersRequest;
import com.reloop.orders.dto.QuoteResponse;
import com.reloop.orders.repository.OfferRepository;
import com.reloop.orders.security.Caller;
import lombok.RequiredArgsConstructor;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Offres « acheté avec » : lecture, publication atomique sous verrou de table, devis d'un panier (prix du catalogue, remises actives). */
@Service
@RequiredArgsConstructor
public class OfferServiceImpl implements OfferService {
    private static final int MAX_LINES = 50;

    private final OfferRepository offers;
    private final OrderService orders;
    private final PricingService pricing;

    @Override
    @Transactional(readOnly = true)
    public List<OfferResponse> activeFor(List<Integer> productIds) {
        if (productIds.isEmpty() || productIds.size() > MAX_LINES) throw invalid("product_ids : 1 à " + MAX_LINES + " produits");
        return offers.findActiveFor(productIds);
    }

    /** UNE transaction : le verrou de table sérialise deux publications simultanées, l'ancien ensemble est désactivé puis le nouveau inséré ou réactivé. */
    @Override
    @Transactional
    public int publish(PublishOffersRequest in, String actor) {
        Set<String> pairs = new HashSet<>();
        for (OfferRequest o : in.items()) {
            if (o.triggerProductId().equals(o.offeredProductId())) throw invalid("un produit ne peut pas se remiser lui-même");
            if (!Double.isFinite(o.score())) throw invalid("score invalide");
            if (!pairs.add(o.triggerProductId() + ":" + o.offeredProductId())) throw invalid("paire en double : " + o.triggerProductId() + " → " + o.offeredProductId());
        }
        offers.lockTable();
        offers.deactivateAll();
        for (OfferRequest o : in.items()) {
            offers.upsert(o.triggerProductId(), o.offeredProductId(), o.discountPercent(), o.score(), in.modelVersion(), actor);
        }
        return in.items().size();
    }

    @Override
    public QuoteResponse quote(List<String> items, Jwt jwt) {
        if (items.isEmpty() || items.size() > MAX_LINES) throw invalid("items : 1 à " + MAX_LINES + " lignes");
        List<OrderLineRequest> lines = items.stream().map(OfferServiceImpl::parse).toList();
        Long customerId = Caller.hasRole(jwt, "admin") || Caller.hasRole(jwt, "sales") ? null : orders.linkedCustomerId(jwt).orElse(null);
        List<OfferPricing.Priced> priced = pricing.price(lines, pricing.loadProducts(lines), customerId);
        long list = priced.stream().mapToLong(p -> p.quantity() * p.listPriceCents()).sum();
        long total = priced.stream().mapToLong(OfferPricing.Priced::totalCents).sum();
        return new QuoteResponse(priced.stream().map(p -> new QuoteResponse.Line(p.productId(), p.quantity(), p.listPriceCents(), p.unitPriceCents(),
                p.discountPercent(), p.withProductId(), p.totalCents())).toList(), list, list - total, total, "EUR");
    }

    static OrderLineRequest parse(String item) {
        if (!item.matches("[1-9][0-9]{0,8}:[1-9][0-9]{0,4}")) throw invalid("items : format « produit:quantité »");
        String[] parts = item.split(":");
        int quantity = Integer.parseInt(parts[1]);
        if (quantity > 10000) throw invalid("quantité maximale : 10000");
        return new OrderLineRequest(Integer.parseInt(parts[0]), quantity);
    }

    private static ApiException invalid(String detail) {
        return new ApiException(422, "VALIDATION_ERROR", detail);
    }
}
