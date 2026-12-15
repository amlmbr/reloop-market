package com.reloop.orders.persistence;

import org.springframework.test.context.DynamicPropertyRegistry;

/** Base PostgreSQL JETABLE (scripts/java_sandbox.py) : schéma réel `orders`, rôle d'exécution orders_svc. Sans RELOOP_IT_DB_URL, les tests concernés sont ignorés. */
final class SandboxDatabase {
    static final String URL_VARIABLE = "RELOOP_IT_DB_URL";

    private SandboxDatabase() {}

    static void register(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", () -> System.getenv(URL_VARIABLE));
        registry.add("spring.datasource.username", () -> "orders_svc");
        registry.add("spring.datasource.password", () -> "sandbox");
    }
}
