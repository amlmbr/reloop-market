package com.reloop.payment;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;
import org.springframework.boot.persistence.autoconfigure.EntityScan;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;
import org.springframework.scheduling.annotation.EnableScheduling;

/** Point d'entrée de payment-service : paiement SIMULÉ. Le scan couvre com.reloop.payment et le module partagé com.reloop.common. */
@EnableScheduling   // purge des clés d'idempotence (reloop-common)
@SpringBootApplication(scanBasePackages = "com.reloop")
@ConfigurationPropertiesScan("com.reloop")
@EntityScan("com.reloop")                 // entités du service ET de reloop-common (outbox, idempotence)
@EnableJpaRepositories("com.reloop")
public class PaymentApplication {
    public static void main(String[] args) {
        SpringApplication.run(PaymentApplication.class, args);
    }
}
