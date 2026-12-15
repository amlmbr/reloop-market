package com.reloop.stock;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;
import org.springframework.boot.persistence.autoconfigure.EntityScan;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;
import org.springframework.scheduling.annotation.EnableScheduling;

/** Point d'entrée de stock-service : stock, entrepôts, réservations atomiques, exemplaires traçables. */
@SpringBootApplication(scanBasePackages = "com.reloop")
@ConfigurationPropertiesScan("com.reloop")
@EntityScan("com.reloop")                 // entités du service ET de reloop-common (outbox, idempotence)
@EnableJpaRepositories("com.reloop")
@EnableScheduling
public class StockApplication {
    public static void main(String[] args) {
        SpringApplication.run(StockApplication.class, args);
    }
}
