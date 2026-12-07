package com.reloop.gateway.exception;

import java.net.SocketTimeoutException;
import java.net.http.HttpTimeoutException;
import java.util.Map;

import com.reloop.common.exception.Problems;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.client.ResourceAccessException;

/** Service amont injoignable ou trop lent : 503 / 504 au format Problem, sans pile d'appel ni nom d'hôte interne. */
@RestControllerAdvice
@Order(Ordered.HIGHEST_PRECEDENCE)
public class UpstreamErrors {
    private static final Logger log = LoggerFactory.getLogger(UpstreamErrors.class);

    @ExceptionHandler(ResourceAccessException.class)
    ResponseEntity<Map<String, Object>> upstream(ResourceAccessException e) {
        log.warn("service amont indisponible : {}", e.getMessage());
        Throwable c = e.getCause();
        boolean timeout = c instanceof SocketTimeoutException || c instanceof HttpTimeoutException;
        return timeout ? Problems.response(504, "UPSTREAM_TIMEOUT", "le service interrogé n'a pas répondu à temps")
                       : Problems.response(503, "UPSTREAM_UNAVAILABLE", "le service interrogé est indisponible");
    }
}
