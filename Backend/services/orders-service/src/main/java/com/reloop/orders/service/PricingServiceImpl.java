package com.reloop.orders.service;

import java.time.OffsetDateTime;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.client.CatalogueClient;
import com.reloop.orders.client.CatalogueClient.Product;
import com.reloop.orders.dto.OrderLineRequest;
import com.reloop.orders.exception.TransientFailure;
import com.reloop.orders.repository.OfferRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Prix d'un panier : catalogue (HTTP, hors transaction) puis offres et historique d'achat du client (lectures en base). */
@Service
@RequiredArgsConstructor
public class PricingServiceImpl implements PricingService {
    private static final long HISTORY_DAYS = 30;

    private final CatalogueClient catalogue;
    private final OfferRepository offers;

    @Override
    public Map<Integer, Product> loadProducts(List<OrderLineRequest> lines) {
        if (new LinkedHashSet<>(lines.stream().map(OrderLineRequest::productId).toList()).size() != lines.size()) {
            throw new ApiException(422, "VALIDATION_ERROR", "un produit ne doit apparaître qu'une fois");
        }
        Map<Integer, Product> out = new LinkedHashMap<>();
        for (OrderLineRequest l : lines) {
            Optional<Product> p;
            try {
                p = catalogue.product(l.productId());
            } catch (TransientFailure e) {
                throw new ApiException(503, "CATALOG_UNAVAILABLE", "catalogue indisponible, réessayez avec la même Idempotency-Key");
            }
            Product prod = p.orElseThrow(() -> new ApiException(422, "PRODUCT_NOT_FOUND", "produit inconnu : " + l.productId()));
            if (!prod.sellable()) throw new ApiException(422, "PRODUCT_UNAVAILABLE", "produit non commandable (archivé ou non publié) : " + l.productId());
            if (!"EUR".equals(prod.currency())) throw new ApiException(422, "VALIDATION_ERROR", "devise non gérée : " + prod.currency());
            out.put(prod.productId(), prod);
        }
        return out;
    }

    @Override
    @Transactional(readOnly = true)
    public List<OfferPricing.Priced> price(List<OrderLineRequest> lines, Map<Integer, Product> products, Long customerId) {
        OffsetDateTime since = OffsetDateTime.now().minusDays(HISTORY_DAYS);
        List<OfferPricing.Line> bought = customerId == null ? List.of()
                : offers.findRecentlyBought(customerId, since).stream().map(r -> new OfferPricing.Line(r.getProductId(), (int) r.getQuantity(), (int) r.getListPriceCents())).toList();
        Set<Integer> used = customerId == null ? Set.of() : new HashSet<>(offers.findRecentlyOrdered(customerId, since));
        List<Integer> triggers = Stream.concat(products.keySet().stream(), bought.stream().map(OfferPricing.Line::productId)).distinct().toList();
        List<OfferPricing.Offer> active = offers.findActiveFor(triggers).stream()
                .map(o -> new OfferPricing.Offer(o.triggerProductId(), o.offeredProductId(), o.discountPercent())).toList();
        return OfferPricing.apply(lines.stream().map(l -> new OfferPricing.Line(l.productId(), l.quantity(), products.get(l.productId()).priceCents())).toList(),
                active, bought, used);
    }
}
