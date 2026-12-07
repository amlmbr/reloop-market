package com.reloop.common.security;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Instant;
import java.util.List;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import tools.jackson.databind.json.JsonMapper;

/** Refus 403 : le journal d'audit nomme l'identité (sub), les rôles et l'action (méthode + chemin), jamais le jeton ; la réponse est un Problem 403. */
class ProblemAuthHandlersTest {
    private final ProblemAuthHandlers handlers = new ProblemAuthHandlers(JsonMapper.builder().build());
    private final Logger audit = (Logger) LoggerFactory.getLogger("reloop.audit");
    private final ListAppender<ILoggingEvent> events = new ListAppender<>();

    @BeforeEach
    void capture() {
        events.start();
        audit.addAppender(events);
    }

    @AfterEach
    void release() {
        audit.detachAppender(events);
        SecurityContextHolder.clearContext();
    }

    @Test
    void forbiddenRefusalLogsIdentityRolesAndActionButNeverTheToken() throws Exception {
        String canary = "marqueur-a-ne-jamais-journaliser";
        Jwt jwt = Jwt.withTokenValue(canary).header("alg", "RS256").subject("user-42").claim("roles", List.of("analyst")).issuedAt(Instant.now()).build();
        SecurityContextHolder.getContext().setAuthentication(new JwtAuthenticationToken(jwt, List.of(new SimpleGrantedAuthority("ROLE_analyst")), "user-42"));
        MockHttpServletResponse res = new MockHttpServletResponse();

        handlers.handle(new MockHttpServletRequest("POST", "/v1/orders"), res, new AccessDeniedException("refus"));

        assertEquals(403, res.getStatus());
        assertTrue(res.getContentAsString().contains("\"code\":\"FORBIDDEN\""));
        String line = events.list.get(0).getFormattedMessage();
        assertTrue(line.contains("POST /v1/orders"), line);
        assertTrue(line.contains("sub=user-42"), line);
        assertTrue(line.contains("ROLE_analyst"), line);
        assertFalse(line.contains(canary), line);
    }

    @Test
    void refusalWithoutAnyAuthenticationStillLogsTheAction() throws Exception {
        MockHttpServletResponse res = new MockHttpServletResponse();
        handlers.handle(new MockHttpServletRequest("GET", "/v1/payments"), res, new AccessDeniedException("refus"));
        assertTrue(events.list.get(0).getFormattedMessage().contains("GET /v1/payments"));
    }
}
