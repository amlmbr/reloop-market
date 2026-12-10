package com.reloop.orders.dto;

import java.util.List;

/** Proposition d'affectation expliquée : meilleur livreur, classement, livreurs écartés avec la raison. Elle n'affecte rien. */
public record SuggestionResponse(Ranked best, List<Ranked> ranking, List<String> excluded, String zone, String note) {
    public record Ranked(long courierId, String name, int load, int capacity, List<String> reasons) {}
}
