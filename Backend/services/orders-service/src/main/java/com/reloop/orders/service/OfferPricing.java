package com.reloop.orders.service;

import java.util.Collection;
import java.util.List;
import java.util.Set;
import java.util.stream.Stream;

/**
 * Règle de prix des offres « acheté avec ». Fonction pure : la même pour le devis affiché et pour la commande facturée.
 *
 * Une ligne B est remisée s'il existe une offre active A → B où A est une autre ligne du panier, ou un produit que ce client a payé
 * récemment ({@code bought}, voir OfferRepository), et si :
 * 1. A est l'article principal : plus cher que B (à prix égal, le plus petit identifiant) — un petit accessoire ne remise pas une grosse pièce,
 *    et deux offres croisées A ↔ B ne remisent qu'une seule des deux lignes ;
 * 2. la quantité de B ne dépasse pas celle de A (dans le panier ou dans les achats récents).
 * S'il y a plusieurs offres applicables, la plus forte gagne. Le prix remisé est arrondi au centime inférieur.
 */
public final class OfferPricing {
    public record Offer(int triggerProductId, int offeredProductId, int discountPercent) {}
    public record Line(int productId, int quantity, long listPriceCents) {}
    public record Priced(int productId, int quantity, long listPriceCents, long unitPriceCents, int discountPercent, Integer withProductId) {
        public long totalCents() { return quantity * unitPriceCents; }
    }

    private OfferPricing() {}

    public static List<Priced> apply(List<Line> lines, Collection<Offer> offers) {
        return apply(lines, offers, List.of(), Set.of());
    }

    /**
     * @param bought        produits payés récemment par le client (identifiant, quantité, prix catalogue payé)
     * @param alreadyUsed   produits déjà commandés récemment : un achat passé ne les remise pas une seconde fois
     */
    public static List<Priced> apply(List<Line> lines, Collection<Offer> offers, List<Line> bought, Set<Integer> alreadyUsed) {
        return lines.stream().map(b -> price(b, alreadyUsed.contains(b.productId()) ? lines : concat(lines, bought), offers)).toList();
    }

    private static List<Line> concat(List<Line> lines, List<Line> bought) {
        return Stream.concat(lines.stream(), bought.stream()).toList();
    }

    private static Priced price(Line b, List<Line> triggers, Collection<Offer> offers) {
        int best = 0;
        Integer with = null;
        for (Offer o : offers) {
            if (o.offeredProductId() != b.productId()) continue;
            for (Line a : triggers) {
                if (a.productId() != o.triggerProductId() || !mainOver(a, b) || b.quantity() > a.quantity()) continue;
                if (o.discountPercent() > best || (o.discountPercent() == best && with != null && a.productId() < with)) {
                    best = o.discountPercent();
                    with = a.productId();
                }
            }
        }
        long unit = b.listPriceCents() * (100 - best) / 100;
        return new Priced(b.productId(), b.quantity(), b.listPriceCents(), unit, best, with);
    }

    private static boolean mainOver(Line a, Line b) {
        if (a.productId() == b.productId()) return false;
        return a.listPriceCents() > b.listPriceCents() || (a.listPriceCents() == b.listPriceCents() && a.productId() < b.productId());
    }
}
