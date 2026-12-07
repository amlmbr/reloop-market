package com.reloop.stock.grpc;

import java.io.File;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.util.concurrent.TimeUnit;

import io.grpc.Grpc;
import io.grpc.InsecureServerCredentials;
import io.grpc.Server;
import io.grpc.ServerCredentials;
import io.grpc.ServerInterceptors;
import io.grpc.TlsServerCredentials;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Component;

/**
 * Serveur gRPC démarré et arrêté avec l'application. TLS dès qu'un certificat est configuré (Compose et Kubernetes le font) ; un fichier
 * configuré mais illisible empêche le démarrage. Le port n'est ni publié sur l'hôte, ni routé par la passerelle.
 */
@Component
public class GrpcServer implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(GrpcServer.class);

    private final InventoryGrpcService service;
    private final GrpcAuthInterceptor auth;
    private final int port;
    private final String certificate;
    private final String privateKey;
    private volatile Server server;

    public GrpcServer(InventoryGrpcService service, GrpcAuthInterceptor auth, @Value("${reloop.grpc.port:9090}") int port,
                      @Value("${reloop.grpc.tls.cert:}") String certificate, @Value("${reloop.grpc.tls.key:}") String privateKey) {
        this.certificate = certificate;
        this.privateKey = privateKey;
        this.service = service;
        this.auth = auth;
        this.port = port;
    }

    @Override
    public void start() {
        try {
            server = Grpc.newServerBuilderForPort(port, credentials())
                    .addService(ServerInterceptors.intercept(service, auth))
                    .maxInboundMessageSize(64 * 1024)   // la plus grande demande valide : 100 identifiants
                    .build()
                    .start();
        } catch (IOException e) {
            throw new UncheckedIOException("serveur gRPC : port " + port + " indisponible", e);
        }
        log.info("serveur gRPC à l'écoute sur le port {} ({})", server.getPort(), certificate.isBlank() ? "SANS TLS" : "TLS");
    }

    private ServerCredentials credentials() throws IOException {
        if (certificate.isBlank() && privateKey.isBlank()) return InsecureServerCredentials.create();
        return TlsServerCredentials.create(new File(certificate), new File(privateKey));
    }

    @Override
    public void stop() {
        Server running = server;
        if (running == null) return;
        running.shutdown();
        try {
            if (!running.awaitTermination(5, TimeUnit.SECONDS)) running.shutdownNow();
        } catch (InterruptedException e) {
            running.shutdownNow();
            Thread.currentThread().interrupt();
        }
        server = null;
    }

    @Override
    public boolean isRunning() {
        return server != null;
    }
}
