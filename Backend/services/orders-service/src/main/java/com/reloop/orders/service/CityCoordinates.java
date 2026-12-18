package com.reloop.orders.service;

import java.util.Map;
import java.util.Optional;

/** Centres des villes du jeu de démonstration. Aucune adresse n'est envoyée à un service de géocodage : une ville inconnue n'a simplement pas de repère. */
final class CityCoordinates {
    private static final Map<String, double[]> CITIES = Map.ofEntries(
            Map.entry("lyon", new double[] {45.7578, 4.8320}), Map.entry("paris", new double[] {48.8566, 2.3522}), Map.entry("lille", new double[] {50.6292, 3.0573}),
            Map.entry("marseille", new double[] {43.2965, 5.3698}), Map.entry("toulouse", new double[] {43.6045, 1.4440}), Map.entry("bordeaux", new double[] {44.8378, -0.5792}),
            Map.entry("nantes", new double[] {47.2184, -1.5536}), Map.entry("strasbourg", new double[] {48.5734, 7.7521}), Map.entry("rennes", new double[] {48.1173, -1.6778}),
            Map.entry("nice", new double[] {43.7102, 7.2620}));

    private CityCoordinates() {}

    static Optional<double[]> of(String city) {
        return city == null ? Optional.empty() : Optional.ofNullable(CITIES.get(city.trim().toLowerCase()));
    }
}
