package com.reloop.stock.grpc;

import java.io.File;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.security.GeneralSecurityException;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

import io.grpc.Grpc;
import io.grpc.InsecureServerCredentials;
import io.grpc.Server;
import io.grpc.ServerCredentials;
import io.grpc.ServerInterceptors;
import io.grpc.TlsServerCredentials;
import io.grpc.util.AdvancedTlsX509KeyManager;
import io.grpc.util.AdvancedTlsX509TrustManager;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Component;

/**
 * Serveur gRPC démarré et arrêté avec l'application. TLS dès qu'un certificat est configuré, TLS MUTUEL dès qu'une autorité des clients l'est
 * (Compose et Kubernetes font les deux) ; un fichier configuré mais illisible empêche le démarrage. Les certificats renouvelés sont relus sans
 * redémarrage. Le port n'est ni publié sur l'hôte, ni routé par la passerelle.
 */
@Component
public class GrpcServer implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(GrpcServer.class);

    private final InventoryGrpcService service;
    private final GrpcAuthInterceptor auth;
    private final GrpcRevocationInterceptor revocation;
    private final int port;
    private final String certificate;
    private final String privateKey;
    private final String clientAuthority;
    private final long reloadSeconds;
    private ScheduledExecutorService reloader;
    private volatile Server server;

    public GrpcServer(InventoryGrpcService service, GrpcAuthInterceptor auth, GrpcRevocationInterceptor revocation, @Value("${reloop.grpc.port:9090}") int port,
                      @Value("${reloop.grpc.tls.cert:}") String certificate, @Value("${reloop.grpc.tls.key:}") String privateKey,
                      @Value("${reloop.grpc.tls.client-ca:}") String clientAuthority, @Value("${reloop.grpc.tls.reload-seconds:30}") long reloadSeconds) {
        this.certificate = certificate;
        this.privateKey = privateKey;
        this.clientAuthority = clientAuthority;
        this.reloadSeconds = reloadSeconds;
        this.service = service;
        this.auth = auth;
        this.revocation = revocation;
        this.port = port;
    }

    @Override
    public void start() {
        try {
            server = Grpc.newServerBuilderForPort(port, credentials())
                    .addService(ServerInterceptors.intercept(service, auth, revocation))   // le dernier s'exécute en premier : certificat, puis jeton
                    .maxInboundMessageSize(64 * 1024)   // la plus grande demande valide : 100 identifiants
                    .build()
                    .start();
        } catch (IOException e) {
            throw new UncheckedIOException("serveur gRPC : port " + port + " indisponible", e);
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("serveur gRPC : certificats illisibles", e);
        }
        log.info("serveur gRPC à l'écoute sur le port {} ({})", server.getPort(),
                certificate.isBlank() ? "SANS TLS" : clientAuthority.isBlank() ? "TLS" : "TLS mutuel");
    }

    private ServerCredentials credentials() throws IOException, GeneralSecurityException {
        if (certificate.isBlank() && privateKey.isBlank()) {
            if (!clientAuthority.isBlank()) throw new IllegalStateException("TLS mutuel demandé sans certificat de serveur");
            return InsecureServerCredentials.create();
        }
        reloader = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread thread = new Thread(r, "grpc-certificats");
            thread.setDaemon(true);
            return thread;
        });
        AdvancedTlsX509KeyManager identity = new AdvancedTlsX509KeyManager();
        identity.updateIdentityCredentials(new File(certificate), new File(privateKey), reloadSeconds, TimeUnit.SECONDS, reloader);
        TlsServerCredentials.Builder tls = TlsServerCredentials.newBuilder().keyManager(identity);
        if (!clientAuthority.isBlank()) {
            AdvancedTlsX509TrustManager clients = AdvancedTlsX509TrustManager.newBuilder()
                    .setVerification(AdvancedTlsX509TrustManager.Verification.CERTIFICATE_ONLY_VERIFICATION)
                    .build();
            clients.updateTrustCredentials(new File(clientAuthority), reloadSeconds, TimeUnit.SECONDS, reloader);
            tls.trustManager(clients).clientAuth(TlsServerCredentials.ClientAuth.REQUIRE);
        }
        return tls.build();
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
        if (reloader != null) reloader.shutdownNow();
    }

    @Override
    public boolean isRunning() {
        return server != null;
    }
}
