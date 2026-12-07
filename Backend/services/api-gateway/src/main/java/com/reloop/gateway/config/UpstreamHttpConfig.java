package com.reloop.gateway.config;

import java.net.http.HttpClient;
import java.time.Duration;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.ClientHttpRequestFactory;
import org.springframework.http.client.JdkClientHttpRequestFactory;

/**
 * Délais EXPLICITES pour les appels vers les services amont : sans eux, un service gelé (connexion acceptée, aucune réponse)
 * bloquerait la requête indéfiniment. Les propriétés `http-client.*` de la gateway n'ont pas eu d'effet constaté sur la lecture
 * (mesuré : > 60 s), d'où cette fabrique fournie explicitement.
 */
@Configuration
class UpstreamHttpConfig {
    @Bean
    ClientHttpRequestFactory gatewayClientHttpRequestFactory(@Value("${reloop.gateway.connect-timeout-ms:2000}") long connectMs,
                                                             @Value("${reloop.gateway.read-timeout-ms:10000}") long readMs) {
        HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofMillis(connectMs)).build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(Duration.ofMillis(readMs));
        return factory;
    }
}
