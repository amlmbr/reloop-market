package com.reloop.gateway;

import com.reloop.common.config.CorrelationFilter;
import com.reloop.common.exception.GlobalExceptionHandler;
import com.reloop.common.security.ProblemAuthHandlers;
import com.reloop.common.security.SecurityConfig;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;
import org.springframework.context.annotation.Import;

/** La gateway n'a pas de base de données : on importe explicitement la sécurité, la corrélation et les erreurs communes. */
@SpringBootApplication(scanBasePackages = "com.reloop.gateway")
@ConfigurationPropertiesScan("com.reloop.gateway")
@Import({SecurityConfig.class, ProblemAuthHandlers.class, CorrelationFilter.class, GlobalExceptionHandler.class})
public class GatewayApplication {
    public static void main(String[] args) {
        SpringApplication.run(GatewayApplication.class, args);
    }
}
