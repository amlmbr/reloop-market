package com.reloop.gateway.security;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

/** Jeton-seau de la gateway : une rafale de `capacity` appels est acceptée, le suivant est refusé avec un délai d'attente, chaque utilisateur a son seau. */
class RateLimitFilterTest {
    private final RateLimitFilter filter = new RateLimitFilter(new RateLimitFilter.Props(2, 1), JsonMapper.builder().build());

    @Test
    void burstIsAcceptedThenRefusedWithARetryDelay() {
        assertEquals(0, filter.tryAcquire("sub:a"));
        assertEquals(0, filter.tryAcquire("sub:a"));
        long wait = filter.tryAcquire("sub:a");
        assertTrue(wait > 0 && wait <= 1000, "délai conseillé en millisecondes : " + wait);
    }

    @Test
    void eachUserHasItsOwnBucket() {
        filter.tryAcquire("sub:a");
        filter.tryAcquire("sub:a");
        assertTrue(filter.tryAcquire("sub:a") > 0);
        assertEquals(0, filter.tryAcquire("sub:b"));
    }
}
