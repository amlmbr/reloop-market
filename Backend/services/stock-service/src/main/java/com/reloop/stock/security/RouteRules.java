package com.reloop.stock.security;

import com.reloop.common.security.RouteRule;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpMethod;

/** Droits par route (voir Backend/contracts/openapi : x-roles). Ordre : du plus spécifique au plus général. */
@Configuration
class RouteRules {
    private static final String[] ADMIN_SA = {"admin", "service_account"};
    private static final String[] STOCK_WRITERS = {"admin", "logistics", "service_account"};
    private static final String[] STOCK_READERS = {"admin", "catalog_manager", "analyst", "logistics", "service_account"};
    private static final String[] RESERVATION_READERS = {"admin", "analyst", "logistics", "service_account"};

    @Bean @Order(0) RouteRule availability() { return new RouteRule(HttpMethod.GET, "/v1/availability", "admin", "catalog_manager", "analyst", "logistics", "sales", "customer", "service_account"); }
    @Bean @Order(1) RouteRule warehouses() { return new RouteRule(HttpMethod.GET, "/v1/warehouses", "admin", "analyst", "logistics"); }
    @Bean @Order(2) RouteRule reservationsRead() { return new RouteRule(HttpMethod.GET, "/v1/inventory/reservations", RESERVATION_READERS); }
    @Bean @Order(2) RouteRule reservationRead() { return new RouteRule(HttpMethod.GET, "/v1/inventory/reservations/*", RESERVATION_READERS); }
    @Bean @Order(3) RouteRule reserve() { return new RouteRule(HttpMethod.POST, "/v1/inventory/reservations", ADMIN_SA); }
    @Bean @Order(4) RouteRule reservationActions() { return new RouteRule(HttpMethod.POST, "/v1/inventory/reservations/*/*", ADMIN_SA); }
    @Bean @Order(4) RouteRule movements() { return new RouteRule(HttpMethod.GET, "/v1/inventory/movements", "admin", "analyst", "logistics", "service_account"); }
    @Bean @Order(5) RouteRule stockRead() { return new RouteRule(HttpMethod.GET, "/v1/inventory", STOCK_READERS); }
    @Bean @Order(6) RouteRule receive() { return new RouteRule(HttpMethod.POST, "/v1/inventory", STOCK_WRITERS); }
    @Bean @Order(8) RouteRule unitsRead() { return new RouteRule(HttpMethod.GET, "/v1/inventory/units", STOCK_READERS); }
    @Bean @Order(8) RouteRule unitRead() { return new RouteRule(HttpMethod.GET, "/v1/inventory/units/*", STOCK_READERS); }
    @Bean @Order(9) RouteRule unitReceive() { return new RouteRule(HttpMethod.POST, "/v1/inventory/units", "admin", "logistics"); }
    @Bean @Order(9) RouteRule unitCheck() { return new RouteRule(HttpMethod.POST, "/v1/inventory/units/*/quality-checks", "admin", "logistics"); }
    @Bean @Order(9) RouteRule unitReserve() { return new RouteRule(HttpMethod.POST, "/v1/inventory/units/*/reserve", ADMIN_SA); }
    @Bean @Order(9) RouteRule unitRelease() { return new RouteRule(HttpMethod.POST, "/v1/inventory/units/*/release", ADMIN_SA); }
    @Bean @Order(9) RouteRule unitInstall() { return new RouteRule(HttpMethod.POST, "/v1/inventory/units/*/install", "admin", "logistics", "service_account"); }
    @Bean @Order(7) RouteRule adjust() { return new RouteRule(HttpMethod.PUT, "/v1/inventory/*", STOCK_WRITERS); }
}
