package com.reloop.stock.config;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.reloop.stock.service.InventoryService;
import com.reloop.stock.service.UnitService;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.security.oauth2.jwt.BadJwtException;
import org.springframework.security.oauth2.jwt.JwtDecoder;

/** Le préchauffage lit des données publiques, ne bloque jamais le démarrage et se désactive : pas de dépendance à Keycloak, à PostgreSQL ni au réseau. */
class StartupWarmupTest {
    private final InventoryService inventory = mock(InventoryService.class);
    private final UnitService units = mock(UnitService.class);
    private final JwtDecoder decoder = mock(JwtDecoder.class);
    private final Logger logger = (Logger) LoggerFactory.getLogger(StartupWarmup.class);
    private ListAppender<ILoggingEvent> logs;

    @BeforeEach
    void capture() {
        logs = new ListAppender<>();
        logs.start();
        logger.addAppender(logs);
    }

    @AfterEach
    void release() {
        logger.detachAppender(logs);
    }

    @Test
    void warms_the_read_paths_and_the_jwks_with_a_forged_token_that_is_refused() {
        when(decoder.decode(anyString())).thenThrow(new BadJwtException("signature invalide"));
        new StartupWarmup(inventory, units, decoder, true, 8).run(null);
        verify(inventory).availability(List.of(0));
        verify(units).inStockByProduct(List.of(0));
        verify(decoder).decode(StartupWarmup.UNSIGNED_PROBE);
        assertTrue(logs.list.stream().anyMatch(e -> e.getFormattedMessage().startsWith("préchauffage terminé")));
    }

    @Test
    void a_failing_step_is_logged_and_never_stops_the_startup() {
        when(inventory.availability(anyList())).thenThrow(new IllegalStateException("base indisponible"));
        when(decoder.decode(anyString())).thenThrow(new IllegalStateException("Keycloak injoignable"));
        assertDoesNotThrow(() -> new StartupWarmup(inventory, units, decoder, true, 8).run(null));
        verify(units).inStockByProduct(List.of(0));         // les étapes suivantes sont tentées malgré l'échec de la première
        assertTrue(logs.list.stream().anyMatch(e -> e.getFormattedMessage().contains("échec IllegalStateException")));
    }

    @Test
    void a_disabled_warmup_touches_nothing() {
        new StartupWarmup(inventory, units, decoder, false, 8).run(null);
        verify(inventory, never()).availability(anyList());
        verify(decoder, never()).decode(anyString());
    }

    @Test
    void an_exhausted_time_budget_skips_the_remaining_steps_instead_of_waiting() {
        new StartupWarmup(inventory, units, decoder, true, 0).run(null);               // budget nul : tout est ignoré, le démarrage continue aussitôt
        verify(inventory, never()).availability(anyList());
        assertTrue(logs.list.stream().anyMatch(e -> e.getFormattedMessage().contains("ignoré (budget de 0 s atteint)")));
    }
}
