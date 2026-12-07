package com.reloop.gateway.security;

import java.io.IOException;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import com.reloop.common.exception.Problems;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.core.annotation.Order;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import tools.jackson.databind.json.JsonMapper;

/**
 * Limitation d'appels par utilisateur (claim sub) : jeton-seau EN MÉMOIRE, appliqué après l'authentification.
 * Limite assumée : le compteur est local à l'instance. Avec plusieurs instances de gateway il faudrait un stockage partagé
 * (Redis), non retenu ici car une seule instance est déployée (voir docs/architecture/gateway.md).
 */
@Component
@Order(0)
public class RateLimitFilter extends OncePerRequestFilter {
    @ConfigurationProperties("reloop.gateway.rate-limit")
    public record Props(double capacity, double refillPerSecond) {}

    private static final class Bucket {
        double tokens;
        long lastNanos;

        Bucket(double tokens, long now) {
            this.tokens = tokens;
            this.lastNanos = now;
        }
    }

    private final Props props;
    private final JsonMapper mapper;
    private final Map<String, Bucket> buckets = new ConcurrentHashMap<>();

    public RateLimitFilter(Props props, JsonMapper mapper) {
        this.props = props;
        this.mapper = mapper;
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest req) {
        return !req.getRequestURI().startsWith("/v1/");
    }

    @Override
    protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain) throws ServletException, IOException {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        String key = auth != null && auth.getPrincipal() instanceof Jwt jwt ? "sub:" + jwt.getSubject() : "ip:" + req.getRemoteAddr();
        long wait = tryAcquire(key);
        if (wait > 0) {
            res.setStatus(429);
            res.setHeader("Retry-After", String.valueOf(Math.max(1, (wait + 999) / 1000)));
            res.setContentType("application/problem+json;charset=UTF-8");
            res.getWriter().write(mapper.writeValueAsString(Problems.body(429, "RATE_LIMITED", "trop d'appels : réessayez dans un instant")));
            return;
        }
        chain.doFilter(req, res);
    }

    /** @return 0 si l'appel est accepté, sinon le délai d'attente conseillé en millisecondes. */
    synchronized long tryAcquire(String key) {
        long now = System.nanoTime();
        Bucket b = buckets.computeIfAbsent(key, k -> new Bucket(props.capacity(), now));
        b.tokens = Math.min(props.capacity(), b.tokens + (now - b.lastNanos) / 1e9 * props.refillPerSecond());
        b.lastNanos = now;
        if (b.tokens >= 1) {
            b.tokens -= 1;
            if (buckets.size() > 10_000) {
                buckets.entrySet().removeIf(e -> now - e.getValue().lastNanos > 600_000_000_000L); // oubli des utilisateurs inactifs
            }
            return 0;
        }
        return (long) Math.ceil((1 - b.tokens) / props.refillPerSecond() * 1000);
    }
}
