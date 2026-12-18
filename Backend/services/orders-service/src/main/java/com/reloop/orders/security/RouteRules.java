package com.reloop.orders.security;

import com.reloop.common.security.RouteRule;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpMethod;

/** Droits par route. Le contrôle d'objet (client A ≠ client B) est fait dans OrderService, pas ici. */
@Configuration
class RouteRules {
    private static final String[] ORDER_READERS = {"admin", "analyst", "logistics", "sales", "service_account", "customer"};

    @Bean @Order(1) RouteRule createOrder() { return new RouteRule(HttpMethod.POST, "/v1/orders", "admin", "sales", "customer"); }
    @Bean @Order(2) RouteRule listOrders() { return new RouteRule(HttpMethod.GET, "/v1/orders", ORDER_READERS); }
    @Bean @Order(3) RouteRule cancel() { return new RouteRule(HttpMethod.POST, "/v1/orders/*/cancel", "admin", "sales", "logistics", "customer"); }
    @Bean @Order(3) RouteRule paymentSession() { return new RouteRule(HttpMethod.POST, "/v1/orders/*/payment-session", "admin", "sales", "customer"); }
    @Bean @Order(3) RouteRule paymentCheck() { return new RouteRule(HttpMethod.POST, "/v1/orders/*/payment-check", "admin", "sales", "customer"); }
    @Bean @Order(3) RouteRule transitions() { return new RouteRule(HttpMethod.POST, "/v1/orders/*/transitions", "admin", "logistics"); }
    @Bean @Order(4) RouteRule getOrder() { return new RouteRule(HttpMethod.GET, "/v1/orders/*", ORDER_READERS); }
    @Bean @Order(5) RouteRule readCustomers() { return new RouteRule(HttpMethod.GET, "/v1/customers", "admin", "sales", "analyst"); }
    // Avant la règle « /v1/customers/* » (réservée au personnel), qui attraperait aussi « me » : la première règle qui correspond l'emporte.
    @Bean @Order(5) RouteRule readOwnCustomer() { return new RouteRule(HttpMethod.GET, "/v1/customers/me", "customer"); }
    @Bean @Order(6) RouteRule writeCustomers() { return new RouteRule(HttpMethod.POST, "/v1/customers", "admin", "sales"); }
    @Bean @Order(6) RouteRule readCustomer() { return new RouteRule(HttpMethod.GET, "/v1/customers/*", "admin", "sales", "analyst"); }
    @Bean @Order(7) RouteRule quote() { return new RouteRule(HttpMethod.GET, "/v1/offers/quote", "admin", "sales", "customer"); }
    @Bean @Order(7) RouteRule cartActivity() { return new RouteRule(HttpMethod.POST, "/v1/carts/activity", "customer"); }
    @Bean @Order(7) RouteRule readOffers() { return new RouteRule(HttpMethod.GET, "/v1/offers", ORDER_READERS); }
    @Bean @Order(7) RouteRule publishOffers() { return new RouteRule(HttpMethod.PUT, "/v1/offers", "admin"); }
    @Bean @Order(7) RouteRule diagnostics() { return new RouteRule(HttpMethod.GET, "/v1/diagnostics", "admin"); }
    @Bean @Order(8) RouteRule deliveriesRead() { return new RouteRule(HttpMethod.GET, "/v1/deliveries/**", "admin", "logistics", "analyst", "courier"); }
    @Bean @Order(8) RouteRule deliveriesList() { return new RouteRule(HttpMethod.GET, "/v1/deliveries", "admin", "logistics", "analyst", "courier"); }
    @Bean @Order(8) RouteRule deliveryReady() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/ready", "admin", "logistics"); }
    @Bean @Order(8) RouteRule deliveryAssign() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/assign", "admin", "logistics"); }
    @Bean @Order(8) RouteRule deliveryReassign() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/reassign", "admin", "logistics"); }
    @Bean @Order(8) RouteRule deliveryUnassign() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/unassign", "admin", "logistics"); }
    @Bean @Order(8) RouteRule deliveryReturn() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/return", "admin", "logistics"); }
    @Bean @Order(8) RouteRule deliveriesReturnReceive() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/return/receive", "admin", "logistics"); }
    @Bean @Order(7) RouteRule orderTracking() { return new RouteRule(HttpMethod.GET, "/v1/orders/*/tracking", "admin", "analyst", "logistics", "sales", "customer"); }
    @Bean @Order(8) RouteRule deliveryPosition() { return new RouteRule(HttpMethod.PUT, "/v1/deliveries/*/position", "courier"); }
    @Bean @Order(8) RouteRule deliveryPickup() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/pickup", "courier"); }
    @Bean @Order(8) RouteRule deliveryStart() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/start", "courier"); }
    @Bean @Order(8) RouteRule deliveryConfirm() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/confirm", "courier"); }
    @Bean @Order(8) RouteRule deliveryIncident() { return new RouteRule(HttpMethod.POST, "/v1/deliveries/*/incident", "courier"); }
    @Bean @Order(9) RouteRule couriersRead() { return new RouteRule(HttpMethod.GET, "/v1/couriers", "admin", "logistics", "analyst"); }
    @Bean @Order(9) RouteRule couriersMe() { return new RouteRule(HttpMethod.GET, "/v1/couriers/me", "courier"); }
    @Bean @Order(9) RouteRule couriersAvailability() { return new RouteRule(HttpMethod.PUT, "/v1/couriers/me/availability", "courier"); }
    @Bean @Order(9) RouteRule couriersAdmin() { return new RouteRule(HttpMethod.POST, "/v1/couriers", "admin"); }
    @Bean @Order(9) RouteRule couriersActive() { return new RouteRule(HttpMethod.PUT, "/v1/couriers/*/active", "admin"); }
}
