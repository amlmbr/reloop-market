package com.reloop.common.persistence;

import com.reloop.common.event.OutboxWriter;
import com.reloop.common.service.IdempotencyService;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.boot.persistence.autoconfigure.EntityScan;
import org.springframework.boot.SpringBootConfiguration;
import org.springframework.context.annotation.Import;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;

/** Contexte minimal des tests de persistance : JPA + les deux composants partagés, sans sécurité ni serveur web. */
@SpringBootConfiguration
@EnableAutoConfiguration
@EntityScan("com.reloop.common")
@EnableJpaRepositories("com.reloop.common")
@Import({IdempotencyService.class, OutboxWriter.class})
class CommonJpaApplication {
}
