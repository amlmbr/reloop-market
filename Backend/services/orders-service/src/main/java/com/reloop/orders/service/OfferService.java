package com.reloop.orders.service;

import java.util.List;

import com.reloop.orders.dto.OfferResponse;
import com.reloop.orders.dto.PublishOffersRequest;
import com.reloop.orders.dto.QuoteResponse;
import org.springframework.security.oauth2.jwt.Jwt;

/** Offres « acheté avec » : lecture, publication par l'administration, devis d'un panier. */
public interface OfferService {

    List<OfferResponse> activeFor(List<Integer> productIds);

    /** Remplace l'ensemble publié (l'ancien est désactivé, jamais supprimé) ; rejouer la même requête donne le même état. Renvoie le nombre d'offres publiées. */
    int publish(PublishOffersRequest in, String actor);

    /** `items` : « produit:quantité ». Les prix viennent du catalogue, jamais de l'appelant. */
    QuoteResponse quote(List<String> items, Jwt jwt);
}
