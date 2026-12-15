package com.reloop.orders.service;

import java.util.List;
import java.util.Map;

import com.reloop.orders.client.CatalogueClient.Product;
import com.reloop.orders.dto.OrderLineRequest;

/** Prix d'un panier : produits lus au catalogue (jamais fournis par l'appelant) puis remises « acheté avec » actives. */
public interface PricingService {

    /** Produits du catalogue pour les lignes demandées ; refuse un produit en double, inconnu, non commandable ou hors EUR ; 503 si le catalogue est injoignable. */
    Map<Integer, Product> loadProducts(List<OrderLineRequest> lines);

    /**
     * Prix facturés : prix du catalogue, moins les remises actives déclenchées par un autre produit du panier ou par un achat récent du client
     * (`customerId` nul : devis du personnel, sans historique).
     */
    List<OfferPricing.Priced> price(List<OrderLineRequest> lines, Map<Integer, Product> products, Long customerId);
}
