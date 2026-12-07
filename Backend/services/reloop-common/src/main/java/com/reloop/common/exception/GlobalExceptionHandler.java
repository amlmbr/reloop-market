package com.reloop.common.exception;

import java.util.Map;
import java.util.stream.Collectors;

import jakarta.servlet.http.HttpServletRequest;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.web.bind.ServletRequestBindingException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.HttpMediaTypeNotSupportedException;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.servlet.resource.NoResourceFoundException;

/** Gestion commune des erreurs : format Problem avec identifiant de corrélation, journal d'audit des refus 401/403. */
@RestControllerAdvice
public class GlobalExceptionHandler {
    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);
    private static final Logger audit = LoggerFactory.getLogger("reloop.audit");

    @ExceptionHandler(ApiException.class)
    ResponseEntity<Map<String, Object>> api(ApiException e) {
        return Problems.response(e.status(), e.code(), e.getMessage());
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    ResponseEntity<Map<String, Object>> invalid(MethodArgumentNotValidException e) {
        String detail = e.getBindingResult().getFieldErrors().stream()
                .map(f -> f.getField() + " : " + f.getDefaultMessage()).collect(Collectors.joining("; "));
        return Problems.response(422, "VALIDATION_ERROR", detail);
    }

    @ExceptionHandler({HttpMessageNotReadableException.class, MethodArgumentTypeMismatchException.class})
    ResponseEntity<Map<String, Object>> unreadable(Exception e) {
        return Problems.response(422, "VALIDATION_ERROR", "requête illisible ou paramètre de type invalide");
    }

    @ExceptionHandler(MissingRequestHeaderException.class)
    ResponseEntity<Map<String, Object>> header(MissingRequestHeaderException e) {
        return Problems.response(422, "VALIDATION_ERROR", "en-tête obligatoire manquant : " + e.getHeaderName());
    }

    /** Paramètre de requête obligatoire absent ou mal lié : erreur du client (422), jamais un 500. */
    @ExceptionHandler(ServletRequestBindingException.class)
    ResponseEntity<Map<String, Object>> binding(ServletRequestBindingException e) {
        return Problems.response(422, "VALIDATION_ERROR", "paramètre de requête obligatoire absent ou invalide");
    }

    /** Refus levé par la sécurité de méthode (@PreAuthorize) : rôle insuffisant -> 403, journalisé (date, sub, action). */
    @ExceptionHandler(AccessDeniedException.class)
    ResponseEntity<Map<String, Object>> denied(AccessDeniedException e, HttpServletRequest req) {
        var auth = SecurityContextHolder.getContext().getAuthentication();
        audit.warn("refus 403 {} {} sub={} roles={}", req.getMethod(), req.getRequestURI(), auth == null ? "?" : auth.getName(),
                auth == null ? "[]" : auth.getAuthorities());
        return Problems.response(403, "FORBIDDEN", "droit insuffisant pour cette opération");
    }

    @ExceptionHandler(NoResourceFoundException.class)
    ResponseEntity<Map<String, Object>> notFound(NoResourceFoundException e) {
        return Problems.response(404, "NOT_FOUND", "ressource introuvable");
    }

    @ExceptionHandler(HttpRequestMethodNotSupportedException.class)
    ResponseEntity<Map<String, Object>> method(HttpRequestMethodNotSupportedException e) {
        return Problems.response(405, "METHOD_NOT_ALLOWED", "méthode non autorisée sur cette ressource");
    }

    @ExceptionHandler(HttpMediaTypeNotSupportedException.class)
    ResponseEntity<Map<String, Object>> media(HttpMediaTypeNotSupportedException e) {
        return Problems.response(415, "UNSUPPORTED_MEDIA_TYPE", "type de contenu non pris en charge");
    }

    @ExceptionHandler(Exception.class)
    ResponseEntity<Map<String, Object>> other(Exception e) {
        log.error("erreur non gérée", e);
        return Problems.response(500, "INTERNAL_ERROR", "erreur interne");
    }
}
