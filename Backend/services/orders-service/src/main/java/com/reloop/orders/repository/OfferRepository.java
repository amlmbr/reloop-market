package com.reloop.orders.repository;

import java.util.Collection;
import java.util.List;

import com.reloop.orders.dto.OfferResponse;
import com.reloop.orders.entity.CrossSellOffer;
import com.reloop.orders.entity.CrossSellOfferId;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/** Offres « acheté avec » (cross_sell_offers) et historique d'achat servant aux remises. */
public interface OfferRepository extends JpaRepository<CrossSellOffer, CrossSellOfferId> {

    @Query("SELECT new com.reloop.orders.dto.OfferResponse(o.triggerProductId, o.offeredProductId, o.discountPercent, o.modelVersion) FROM CrossSellOffer o "
            + "WHERE o.active = true AND o.triggerProductId IN :triggerProductIds ORDER BY o.triggerProductId, o.offeredProductId")
    List<OfferResponse> findActiveFor(@Param("triggerProductIds") Collection<Integer> triggerProductIds);

    /** Produits payés par ce client dans les 30 derniers jours (fenêtre sur l'horloge de la BASE, comme `created_at`) : {identifiant, quantité, prix catalogue}. */
    @Query("SELECT i.productId AS productId, SUM(i.quantity) AS quantity, MAX(COALESCE(i.listUnitPriceCents, i.unitPriceCents)) AS listPriceCents "
            + "FROM OrderItem i JOIN i.order o WHERE o.customer.id = :customerId AND o.status IN ('PAID','PREPARING','SHIPPED','DELIVERED') AND o.createdAt >= CURRENT_TIMESTAMP - 30 day "
            + "GROUP BY i.productId")
    List<BoughtProduct> findRecentlyBought(@Param("customerId") long customerId);

    /** Produits déjà commandés dans les 30 derniers jours (commandes non échouées ; horloge de la base) : plus de remise « après achat » pour eux. */
    @Query("SELECT DISTINCT i.productId FROM OrderItem i JOIN i.order o WHERE o.customer.id = :customerId AND o.status NOT IN ('CANCELLED','PAYMENT_FAILED') AND o.createdAt >= CURRENT_TIMESTAMP - 30 day")
    List<Integer> findRecentlyOrdered(@Param("customerId") long customerId);

    /** SQL explicite conservé : le verrou de table sérialise deux publications simultanées (l'ensemble publié est REMPLACÉ, pas fusionné). */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = "LOCK TABLE cross_sell_offers IN EXCLUSIVE MODE", nativeQuery = true)
    void lockTable();

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE CrossSellOffer o SET o.active = false WHERE o.active = true")
    int deactivateAll();

    /** SQL explicite conservé : insère l'offre ou la réactive (clé = les deux produits) en une instruction. */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = """
            INSERT INTO cross_sell_offers (trigger_product_id, offered_product_id, discount_percent, score, model_version, published_by)
            VALUES (:trigger, :offered, :discount, :score, :modelVersion, :publishedBy)
            ON CONFLICT (trigger_product_id, offered_product_id) DO UPDATE SET discount_percent = excluded.discount_percent,
                score = excluded.score, model_version = excluded.model_version, published_by = excluded.published_by,
                published_at = now(), active = TRUE""", nativeQuery = true)
    int upsert(@Param("trigger") int trigger, @Param("offered") int offered, @Param("discount") int discount, @Param("score") double score,
               @Param("modelVersion") String modelVersion, @Param("publishedBy") String publishedBy);

    interface BoughtProduct {
        int getProductId();
        long getQuantity();
        long getListPriceCents();
    }
}
