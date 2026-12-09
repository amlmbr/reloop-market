package com.reloop.common.security;

import java.util.Collection;
import java.util.List;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.annotation.method.configuration.EnableMethodSecurity;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.oauth2.core.DelegatingOAuth2TokenValidator;
import org.springframework.security.oauth2.core.OAuth2Error;
import org.springframework.security.oauth2.core.OAuth2TokenValidator;
import org.springframework.security.oauth2.core.OAuth2TokenValidatorResult;
import org.springframework.security.oauth2.jose.jws.SignatureAlgorithm;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.security.oauth2.jwt.JwtValidators;
import org.springframework.security.oauth2.jwt.NimbusJwtDecoder;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationConverter;
import org.springframework.security.web.SecurityFilterChain;

/**
 * Resource Server OAuth2 : signature (RS256 uniquement, clés JWKS), issuer, audience, expiration/nbf, type Bearer.
 * Les rôles viennent du claim `roles` du jeton validé, jamais d'un en-tête X-User / X-Roles. Chaque service valide le jeton
 * lui-même, en plus de la gateway. L'API est sans cookie ni session : CSRF sans objet (jeton Bearer explicite).
 */
@Configuration
@EnableMethodSecurity
@EnableConfigurationProperties(ReloopSecurityProperties.class)
public class SecurityConfig {

    @Bean
    SecurityFilterChain filterChain(HttpSecurity http, ProblemAuthHandlers handlers, JwtAuthenticationConverter converter,
                                    ObjectProvider<RouteRule> rules, ObjectProvider<PublicRoute> publicRoutes) throws Exception {
        http.csrf(c -> c.disable())
            .sessionManagement(s -> s.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
            .authorizeHttpRequests(a -> {
                a.requestMatchers("/actuator/health", "/actuator/health/**", "/actuator/info").permitAll();
                // Métriques Prometheus : sans donnée personnelle ni secret ; non routées par la gateway, joignables seulement depuis le réseau Docker / localhost.
                a.requestMatchers("/actuator/prometheus").permitAll();
                publicRoutes.orderedStream().forEach(r -> a.requestMatchers(r.method(), r.pattern()).permitAll());   // webhooks : authentifiés par signature
                rules.orderedStream().forEach(r -> a.requestMatchers(r.method(), r.pattern()).hasAnyRole(r.roles()));
                a.requestMatchers("/v1/**").authenticated();
                a.anyRequest().denyAll();
            })
            .oauth2ResourceServer(o -> o
                .jwt(j -> j.jwtAuthenticationConverter(converter))
                .authenticationEntryPoint(handlers)
                .accessDeniedHandler(handlers))
            .exceptionHandling(e -> e.authenticationEntryPoint(handlers).accessDeniedHandler(handlers));
        return http.build();
    }

    @Bean
    JwtDecoder jwtDecoder(ReloopSecurityProperties props) {
        NimbusJwtDecoder decoder = NimbusJwtDecoder.withJwkSetUri(props.jwksUri())
                .jwsAlgorithm(SignatureAlgorithm.RS256).build();
        OAuth2TokenValidator<Jwt> audience = jwt -> jwt.getAudience() != null && jwt.getAudience().contains(props.audience())
                ? OAuth2TokenValidatorResult.success()
                : OAuth2TokenValidatorResult.failure(new OAuth2Error("invalid_token", "audience incorrecte", null));
        OAuth2TokenValidator<Jwt> accessTokenOnly = jwt -> {
            String typ = jwt.getClaimAsString("typ");
            return typ == null || "Bearer".equals(typ) ? OAuth2TokenValidatorResult.success()
                    : OAuth2TokenValidatorResult.failure(new OAuth2Error("invalid_token", "type de jeton non accepté", null));
        };
        decoder.setJwtValidator(new DelegatingOAuth2TokenValidator<>(
                JwtValidators.createDefaultWithIssuer(props.issuer()), audience, accessTokenOnly));
        return decoder;
    }

    @Bean
    JwtAuthenticationConverter jwtAuthenticationConverter() {
        JwtAuthenticationConverter c = new JwtAuthenticationConverter();
        c.setJwtGrantedAuthoritiesConverter(SecurityConfig::authorities);
        return c;
    }

    private static Collection<GrantedAuthority> authorities(Jwt jwt) {
        List<String> roles = jwt.getClaimAsStringList("roles");
        if (roles == null) return List.of();
        return roles.stream().<GrantedAuthority>map(r -> new SimpleGrantedAuthority("ROLE_" + r)).toList();
    }
}
