package com.reloop.orders.service;

import java.util.List;
import java.util.Set;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.service.OfferPricing.Line;
import com.reloop.orders.service.OfferPricing.Offer;
import com.reloop.orders.service.OfferPricing.Priced;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;

/** Règle de prix des remises « acheté avec » (fonction pure) et lecture des lignes d'un devis. */
class OfferPricingTest {
    private static final Line PUMP = new Line(1, 1, 10_000);
    private static final Line SEAL = new Line(2, 1, 999);

    @Test
    void discountsTheCheaperProductBoughtWithTheMainOne() {
        List<Priced> out = OfferPricing.apply(List.of(PUMP, SEAL), List.of(new Offer(1, 2, 10)));
        assertEquals(10_000, out.get(0).unitPriceCents());
        assertEquals(899, out.get(1).unitPriceCents()); // 999 × 0,9 = 899,1 -> centime inférieur
        assertEquals(10, out.get(1).discountPercent());
        assertEquals(1, out.get(1).withProductId());
        assertEquals(999, out.get(1).listPriceCents());
    }

    @Test
    void noDiscountWithoutTheTriggerInTheBasket() {
        Priced seal = OfferPricing.apply(List.of(SEAL), List.of(new Offer(1, 2, 10))).get(0);
        assertEquals(999, seal.unitPriceCents());
        assertEquals(0, seal.discountPercent());
        assertNull(seal.withProductId());
    }

    @Test
    void aCheapAccessoryNeverDiscountsTheExpensivePart() {
        List<Priced> out = OfferPricing.apply(List.of(PUMP, SEAL), List.of(new Offer(2, 1, 30)));
        assertEquals(10_000, out.get(0).unitPriceCents());
        assertEquals(999, out.get(1).unitPriceCents());
    }

    @Test
    void mutualOffersAtTheSamePriceDiscountOnlyOneLine() {
        List<Priced> out = OfferPricing.apply(List.of(new Line(7, 1, 500), new Line(8, 1, 500)), List.of(new Offer(7, 8, 10), new Offer(8, 7, 10)));
        assertEquals(500, out.get(0).unitPriceCents());
        assertEquals(450, out.get(1).unitPriceCents());
    }

    @Test
    void quantityOfTheDiscountedProductCannotExceedTheMainOne() {
        Priced two = OfferPricing.apply(List.of(PUMP, new Line(2, 2, 999)), List.of(new Offer(1, 2, 10))).get(1);
        assertEquals(0, two.discountPercent());
        Priced ok = OfferPricing.apply(List.of(new Line(1, 2, 10_000), new Line(2, 2, 999)), List.of(new Offer(1, 2, 10))).get(1);
        assertEquals(10, ok.discountPercent());
        assertEquals(1798, ok.totalCents());
    }

    @Test
    void theStrongestApplicableOfferWinsAndIsNeverAdded() {
        Priced seal = OfferPricing.apply(List.of(PUMP, new Line(3, 1, 20_000), SEAL), List.of(new Offer(1, 2, 5), new Offer(3, 2, 15))).get(2);
        assertEquals(15, seal.discountPercent());
        assertEquals(3, seal.withProductId());
        assertEquals(849, seal.unitPriceCents());
    }

    @Test
    void aRecentPurchaseDiscountsTheRelatedProductOnce() {
        List<Offer> offers = List.of(new Offer(1, 2, 10));
        Priced after = OfferPricing.apply(List.of(SEAL), offers, List.of(PUMP), Set.of()).get(0);
        assertEquals(10, after.discountPercent());
        assertEquals(1, after.withProductId());
        Priced again = OfferPricing.apply(List.of(SEAL), offers, List.of(PUMP), Set.of(2)).get(0);
        assertEquals(0, again.discountPercent());
        Priced tooMany = OfferPricing.apply(List.of(new Line(2, 5, 999)), offers, List.of(PUMP), Set.of()).get(0);
        assertEquals(0, tooMany.discountPercent());
        // même déjà commandé, le produit reste remisé s'il est pris avec le principal dans le même panier
        assertEquals(10, OfferPricing.apply(List.of(PUMP, SEAL), offers, List.of(), Set.of(2)).get(1).discountPercent());
    }

    @Test
    void quoteLinesAreStrictlyParsed() {
        assertEquals(12, OfferServiceImpl.parse("12:3").productId());
        assertEquals(3, OfferServiceImpl.parse("12:3").quantity());
        for (String bad : List.of("12", "0:1", "1:0", "1:10001", "a:1", "1:1:1", "-1:1")) {
            assertThrows(ApiException.class, () -> OfferServiceImpl.parse(bad), bad);
        }
    }
}
