package com.reloop.stock.config;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import com.reloop.stock.service.InventoryService;
import com.reloop.stock.service.UnitService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.stereotype.Component;

/**
 * Préchauffage AVANT d'annoncer le service prêt. Après un redémarrage, le premier appel réel payait le démarrage à froid de la JVM : première requête JPA (plan de requête, connexion
 * du pool), premier décodage de jeton (chargement des clés JWKS de Keycloak, classes de signature). Mesuré le 2026-12-16 (docs/evidence/recette-interfaces-et-assistants/anomalies) :
 * durée du premier appel gRPC d'inventaire VUE PAR stock-service, 0,2 s à vide et 1,06 à 1,27 s sous charge du processeur, contre 0,02 à 0,04 s pour le deuxième appel ; or repairs-service
 * n'attend que 2 s au total.
 *
 * Un {@link ApplicationRunner} s'exécute après le démarrage du serveur gRPC et AVANT la publication de l'état de disponibilité : `/actuator/health/readiness` répond « hors service »
 * tant que ce préchauffage dure, donc les clients (Compose, tests, orchestrateur) n'envoient pas leur premier appel à une JVM froide. Ne lit que des données publiques de lecture
 * (une référence inexistante, un jeton fabriqué non signé qui est refusé) : aucune écriture, aucun secret. Jamais bloquant plus de `reloop.warmup.timeout-seconds` ; un échec est journalisé
 * et le service démarre quand même (le préchauffage améliore la latence, il ne conditionne pas la correction).
 */
@Component
public class StartupWarmup implements ApplicationRunner {
    private static final Logger log = LoggerFactory.getLogger(StartupWarmup.class);
    /** Jeton RS256 fabriqué (en-tête et corps quelconques, signature invalide) : le décodeur charge les clés puis le refuse. */
    static final String UNSIGNED_PROBE = "eyJhbGciOiJSUzI1NiIsImtpZCI6Indhcm11cCIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ3YXJtdXAiLCJleHAiOjF9.c2lnbmF0dXJlLWludmFsaWRl";

    private final InventoryService inventory;
    private final UnitService units;
    private final JwtDecoder decoder;
    private final boolean enabled;
    private final long budgetMillis;

    public StartupWarmup(InventoryService inventory, UnitService units, JwtDecoder decoder, @Value("${reloop.warmup.enabled:true}") boolean enabled,
                         @Value("${reloop.warmup.timeout-seconds:8}") long timeoutSeconds) {
        this.inventory = inventory;
        this.units = units;
        this.decoder = decoder;
        this.enabled = enabled;
        this.budgetMillis = timeoutSeconds * 1000;
    }

    @Override
    public void run(ApplicationArguments args) {
        if (!enabled) {
            log.info("préchauffage désactivé (reloop.warmup.enabled=false)");
            return;
        }
        long started = System.nanoTime();
        List<String> done = new ArrayList<>();
        Map<String, Runnable> steps = new LinkedHashMap<>();
        steps.put("disponibilité (JPA)", () -> inventory.availability(List.of(0)));
        steps.put("exemplaires certifiés (JPA)", () -> units.inStockByProduct(List.of(0)));
        steps.put("clés JWKS", () -> {
            try {
                decoder.decode(UNSIGNED_PROBE);
            } catch (RuntimeException expected) {
                // le jeton fabriqué est refusé : c'est voulu, seules les clés chargées et les classes de signature préchauffées comptent
            }
        });
        for (var step : steps.entrySet()) {
            if (elapsedMillis(started) >= budgetMillis) {
                done.add(step.getKey() + " : ignoré (budget de " + budgetMillis / 1000 + " s atteint)");
                continue;
            }
            long t0 = System.nanoTime();
            try {
                step.getValue().run();
                done.add(step.getKey() + " " + elapsedMillis(t0) + " ms");
            } catch (RuntimeException e) {
                done.add(step.getKey() + " : échec " + e.getClass().getSimpleName());
            }
        }
        log.info("préchauffage terminé en {} ms : {}", elapsedMillis(started), String.join(" ; ", done));
    }

    private static long elapsedMillis(long since) {
        return (System.nanoTime() - since) / 1_000_000;
    }
}
