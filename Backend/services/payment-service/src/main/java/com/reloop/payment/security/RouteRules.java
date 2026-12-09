package com.reloop.payment.security;

import com.reloop.common.security.PublicRoute;
import com.reloop.common.security.RouteRule;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpMethod;

/** Paiements : réservés à admin et aux comptes techniques (jamais à un client ni à un rôle métier). */
@Configuration
class RouteRules {
    @Bean @Order(1) RouteRule create() { return new RouteRule(HttpMethod.POST, "/v1/payments", "admin", "service_account"); }
    @Bean @Order(2) RouteRule readByOrder() { return new RouteRule(HttpMethod.GET, "/v1/payments", "admin", "service_account"); }
    @Bean @Order(2) RouteRule refund() { return new RouteRule(HttpMethod.POST, "/v1/payments/*/refund", "admin", "service_account"); }
    @Bean @Order(2) RouteRule checkoutSession() { return new RouteRule(HttpMethod.POST, "/v1/payments/*/checkout-session", "admin", "service_account"); }
    /** Webhook du fournisseur : pas de jeton, signature obligatoire (voir PaymentService.stripeWebhook) ; non routé par la gateway. */
    @Bean PublicRoute stripeWebhook() { return new PublicRoute(HttpMethod.POST, "/v1/payments/webhooks/stripe"); }
    @Bean @Order(3) RouteRule readById() { return new RouteRule(HttpMethod.GET, "/v1/payments/*", "admin", "service_account"); }
}
