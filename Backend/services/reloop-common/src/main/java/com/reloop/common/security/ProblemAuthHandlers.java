package com.reloop.common.security;

import java.io.IOException;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import com.reloop.common.exception.Problems;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.AuthenticationEntryPoint;
import org.springframework.security.web.access.AccessDeniedHandler;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/** 401 (jeton absent/invalide/expiré) et 403 (filtre) au format Problem ; chaque refus est journalisé sans le jeton. */
@Component
public class ProblemAuthHandlers implements AuthenticationEntryPoint, AccessDeniedHandler {
    private static final Logger audit = LoggerFactory.getLogger("reloop.audit");
    private final JsonMapper mapper;

    public ProblemAuthHandlers(JsonMapper mapper) { this.mapper = mapper; }

    @Override
    public void commence(HttpServletRequest req, HttpServletResponse res, AuthenticationException ex) throws IOException {
        audit.warn("refus 401 {} {}", req.getMethod(), req.getRequestURI());
        res.setHeader(HttpHeaders.WWW_AUTHENTICATE, "Bearer");
        write(res, 401, "UNAUTHENTICATED", "jeton absent, invalide ou expiré");
    }

    @Override
    public void handle(HttpServletRequest req, HttpServletResponse res, AccessDeniedException ex) throws IOException {
        var auth = SecurityContextHolder.getContext().getAuthentication();   // identité et rôles du jeton validé (jamais le jeton lui-même)
        audit.warn("refus 403 {} {} sub={} roles={}", req.getMethod(), req.getRequestURI(), auth == null ? "?" : auth.getName(),
                auth == null ? "[]" : auth.getAuthorities());
        write(res, 403, "FORBIDDEN", "droit insuffisant");
    }

    private void write(HttpServletResponse res, int status, String code, String detail) throws IOException {
        res.setStatus(status);
        res.setContentType(MediaType.APPLICATION_PROBLEM_JSON_VALUE + ";charset=UTF-8");
        res.setCharacterEncoding("UTF-8");
        res.getWriter().write(mapper.writeValueAsString(Problems.body(status, code, detail)));
    }
}
