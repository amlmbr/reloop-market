package com.reloop.orders.client;

import java.util.Map;
import java.util.Optional;

import com.reloop.orders.exception.TransientFailure;
import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;

/** Client du catalog-service (GraphQL, via la requête `product`). Le prix et la vendabilité viennent TOUJOURS du catalogue, jamais du frontend. */
@Component
public class CatalogueClient {
    public record Product(int productId, String sku, String name, long priceCents, String currency, String status, String lifecycle) {
        public boolean sellable() { return "ACTIVE".equals(status) && "PUBLISHED".equals(lifecycle); }
    }

    private final ResilientHttpClient http;
    private final ServiceTokenProvider tokens;

    public CatalogueClient(ResilientHttpClient http, ServiceTokenProvider tokens) {
        this.http = http;
        this.tokens = tokens;
    }

    public Optional<Product> product(int productId) {
        Map<String, Object> body = Map.of("query",
                "query($i:Int!){ product(productId:$i){ productId sku name priceCents currency status lifecycle } }",
                "variables", Map.of("i", productId));
        DownstreamResponse r = http.call("catalog", true, HttpMethod.POST, http.props().catalogUrl() + "/v1/catalog/graphql", tokens.headers(null, null), body);
        if (r.status() != 200) throw new TransientFailure("catalog : HTTP " + r.status());
        if (r.body().get("errors") != null) throw new TransientFailure("catalog : erreur GraphQL");
        @SuppressWarnings("unchecked") Map<String, Object> data = (Map<String, Object>) r.body().get("data");
        @SuppressWarnings("unchecked") Map<String, Object> p = data == null ? null : (Map<String, Object>) data.get("product");
        if (p == null) return Optional.empty();
        return Optional.of(new Product(((Number) p.get("productId")).intValue(), (String) p.get("sku"), (String) p.get("name"),
                ((Number) p.get("priceCents")).longValue(), (String) p.get("currency"), (String) p.get("status"), (String) p.get("lifecycle")));
    }
}
