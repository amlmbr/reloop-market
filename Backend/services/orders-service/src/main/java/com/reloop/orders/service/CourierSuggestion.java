package com.reloop.orders.service;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

/**
 * Proposition d'affectation EXPLIQUÉE : règles simples (livreur actif, disponibilité déclarée, zone desservie, capacité, charge actuelle). Aucun trajet optimal n'est calculé :
 * ni carte ni distances ne sont disponibles. La proposition n'affecte rien ; l'application garde le choix final selon les droits et la politique configurée.
 */
public final class CourierSuggestion {
    private CourierSuggestion() {}

    public record Candidate(long id, String name, List<String> zones, int capacity, int load, boolean active, boolean available) {}

    public record Ranked(long courierId, String name, int load, int capacity, List<String> reasons) {}

    public record Result(Ranked best, List<Ranked> ranking, List<String> excluded) {}

    /** Écarte (avec la raison) les livreurs inéligibles, classe les autres par taux de charge puis charge puis identifiant (ordre stable). */
    public static Result propose(String zone, List<Candidate> candidates) {
        List<Ranked> ok = new ArrayList<>();
        List<String> excluded = new ArrayList<>();
        for (Candidate c : candidates.stream().sorted(Comparator.comparingLong(Candidate::id)).toList()) {
            String why = null;
            if (!c.active()) why = "profil inactif";
            else if (!c.available()) why = "disponibilité non déclarée";
            else if (zone == null || zone.isBlank()) why = null;   // zone inconnue : aucun filtre de zone, signalé dans les raisons
            else if (!c.zones().contains(zone)) why = "zone " + zone + " non desservie";
            if (why == null && c.load() >= c.capacity()) why = "capacité atteinte (" + c.load() + "/" + c.capacity() + ")";
            if (why != null) { excluded.add(c.name() + " : " + why); continue; }
            List<String> reasons = new ArrayList<>();
            reasons.add("disponible");
            reasons.add(zone == null || zone.isBlank() ? "zone de la livraison inconnue : filtre de zone non appliqué" : "dessert la zone " + zone);
            reasons.add("charge " + c.load() + "/" + c.capacity());
            ok.add(new Ranked(c.id(), c.name(), c.load(), c.capacity(), reasons));
        }
        ok.sort(Comparator.comparingDouble((Ranked r) -> (double) r.load() / r.capacity()).thenComparingInt(Ranked::load).thenComparingLong(Ranked::courierId));
        return new Result(ok.isEmpty() ? null : ok.get(0), ok, excluded);
    }
}
