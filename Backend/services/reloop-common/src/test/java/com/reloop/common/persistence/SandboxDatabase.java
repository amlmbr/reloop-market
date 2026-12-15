package com.reloop.common.persistence;

import org.springframework.test.context.DynamicPropertyRegistry;

/**
 * Accès à la base PostgreSQL JETABLE (scripts/java_sandbox.py) pour les tests d'intégration : schéma réel produit par les migrations Flyway des services,
 * rôle d'exécution du service (jamais le propriétaire ni le superutilisateur). Sans RELOOP_IT_DB_URL, les tests concernés sont ignorés (pas de base : pas de test).
 */
public final class SandboxDatabase {
    public static final String URL_VARIABLE = "RELOOP_IT_DB_URL";

    private SandboxDatabase() {}

    public static void register(DynamicPropertyRegistry registry, String role) {
        registry.add("spring.datasource.url", () -> System.getenv(URL_VARIABLE));
        registry.add("spring.datasource.username", () -> role);
        registry.add("spring.datasource.password", () -> "sandbox");
    }
}
