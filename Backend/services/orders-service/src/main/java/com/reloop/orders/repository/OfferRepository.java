package com.reloop.orders.repository;

import java.util.Collection;
import java.util.List;

import com.reloop.orders.dto.OfferRequest;
import com.reloop.orders.dto.OfferResponse;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Accès SQL à `cross_sell_offers`. Les transactions sont ouvertes par la couche services. */
@Repository
public class OfferRepository {
    private final JdbcClient jdbc;

    public OfferRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    public List<OfferResponse> activeFor(Collection<Integer> triggerProductIds) {
        return jdbc.sql("""
                        SELECT trigger_product_id, offered_product_id, discount_percent, model_version FROM cross_sell_offers
                        WHERE active AND trigger_product_id IN (:ids) ORDER BY trigger_product_id, offered_product_id""")
                .param("ids", triggerProductIds)
                .query((rs, n) -> new OfferResponse(rs.getInt(1), rs.getInt(2), rs.getInt(3), rs.getString(4))).list();
    }

    /** Produits payés par ce client dans les 30 derniers jours : {identifiant, quantité, prix catalogue}. */
    public List<int[]> recentlyBought(long customerId) {
        return jdbc.sql("""
                        SELECT i.product_id, sum(i.quantity)::int, max(coalesce(i.list_unit_price_cents, i.unit_price_cents))::int
                        FROM order_items i JOIN orders o ON o.id = i.order_id
                        WHERE o.customer_id = ? AND o.status IN ('PAID','PREPARING','SHIPPED','DELIVERED') AND o.created_at >= now() - interval '30 days'
                        GROUP BY i.product_id""")
                .param(customerId).query((rs, n) -> new int[] {rs.getInt(1), rs.getInt(2), rs.getInt(3)}).list();
    }

    /** Produits déjà commandés dans les 30 derniers jours (commandes non échouées) : plus de remise « après achat » pour eux. */
    public List<Integer> recentlyOrdered(long customerId) {
        return jdbc.sql("""
                        SELECT DISTINCT i.product_id FROM order_items i JOIN orders o ON o.id = i.order_id
                        WHERE o.customer_id = ? AND o.status NOT IN ('CANCELLED','PAYMENT_FAILED') AND o.created_at >= now() - interval '30 days'""")
                .param(customerId).query(Integer.class).list();
    }

    /** Remplace l'ensemble publié : l'ancien est désactivé, le nouveau inséré ou réactivé. Le verrou sérialise deux publications simultanées. */
    public void replaceAll(String modelVersion, List<OfferRequest> offers, String publishedBy) {
        jdbc.sql("LOCK TABLE cross_sell_offers IN EXCLUSIVE MODE").update();
        jdbc.sql("UPDATE cross_sell_offers SET active = FALSE WHERE active").update();
        for (OfferRequest o : offers) {
            jdbc.sql("""
                            INSERT INTO cross_sell_offers (trigger_product_id, offered_product_id, discount_percent, score, model_version, published_by)
                            VALUES (?, ?, ?, ?, ?, ?)
                            ON CONFLICT (trigger_product_id, offered_product_id) DO UPDATE SET discount_percent = excluded.discount_percent,
                                score = excluded.score, model_version = excluded.model_version, published_by = excluded.published_by,
                                published_at = now(), active = TRUE""")
                    .params(o.triggerProductId(), o.offeredProductId(), o.discountPercent(), o.score(), modelVersion, publishedBy).update();
        }
    }
}
