package com.reloop.gateway.security;

import java.io.IOException;
import java.util.Collections;
import java.util.Enumeration;
import java.util.List;
import java.util.Set;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletRequestWrapper;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * Retire les en-têtes que seul l'intérieur de la plateforme peut poser : X-User / X-Roles (jamais source d'identité),
 * X-On-Behalf-Of (traçabilité interne) et X-Simulate* (simulation de paiement réservée aux environnements de démonstration
 * qui appellent les services en direct). L'identité d'un appel vient UNIQUEMENT du jeton Bearer, revalidé par chaque service.
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 10)
public class HeaderSanitizerFilter extends OncePerRequestFilter {
    private static final Set<String> BLOCKED = Set.of("x-user", "x-roles", "x-user-id", "x-on-behalf-of", "x-simulate", "x-simulate-payment");

    @Override
    protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain) throws ServletException, IOException {
        chain.doFilter(new HttpServletRequestWrapper(req) {
            @Override
            public String getHeader(String name) {
                return BLOCKED.contains(name.toLowerCase()) ? null : super.getHeader(name);
            }

            @Override
            public Enumeration<String> getHeaders(String name) {
                return BLOCKED.contains(name.toLowerCase()) ? Collections.emptyEnumeration() : super.getHeaders(name);
            }

            @Override
            public Enumeration<String> getHeaderNames() {
                List<String> names = Collections.list(super.getHeaderNames()).stream().filter(n -> !BLOCKED.contains(n.toLowerCase())).toList();
                return Collections.enumeration(names);
            }
        }, res);
    }
}
