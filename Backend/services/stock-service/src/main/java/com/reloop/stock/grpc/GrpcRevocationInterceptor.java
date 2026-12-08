package com.reloop.stock.grpc;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.security.GeneralSecurityException;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.security.cert.X509CRL;
import java.security.cert.X509Certificate;
import java.util.Date;

import javax.net.ssl.SSLPeerUnverifiedException;
import javax.net.ssl.SSLSession;

import io.grpc.Grpc;
import io.grpc.Metadata;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.grpc.ServerInterceptor;
import io.grpc.Status;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/**
 * Révocation des certificats clients, contrôlée à CHAQUE appel : l'effet est immédiat, même sur une connexion déjà ouverte. La liste est
 * relue dès que son fichier change. Configurée mais absente, illisible, périmée ou non signée par une autorité connue : tout est refusé.
 */
@Component
public class GrpcRevocationInterceptor implements ServerInterceptor {
    private static final Logger log = LoggerFactory.getLogger(GrpcRevocationInterceptor.class);

    private record Loaded(FileTime modified, X509CRL list) {
    }

    private final String listFile;
    private final String authorityFile;
    private volatile Loaded loaded;

    public GrpcRevocationInterceptor(@Value("${reloop.grpc.tls.crl:}") String listFile, @Value("${reloop.grpc.tls.client-ca:}") String authorityFile) {
        this.listFile = listFile;
        this.authorityFile = authorityFile;
    }

    @Override
    public <Q, A> ServerCall.Listener<Q> interceptCall(ServerCall<Q, A> call, Metadata headers, ServerCallHandler<Q, A> next) {
        if (listFile.isBlank()) return next.startCall(call, headers);
        String refusal = refusal(call.getAttributes().get(Grpc.TRANSPORT_ATTR_SSL_SESSION));
        if (refusal == null) return next.startCall(call, headers);
        log.warn("appel gRPC refusé : {}", refusal);
        call.close(Status.UNAUTHENTICATED.withDescription(refusal), new Metadata());
        return new ServerCall.Listener<>() {
        };
    }

    private String refusal(SSLSession session) {
        if (session == null) return "certificat client absent";
        try {
            Certificate peer = session.getPeerCertificates()[0];
            return currentList().isRevoked(peer) ? "certificat client révoqué" : null;
        } catch (SSLPeerUnverifiedException e) {
            return "certificat client absent";
        } catch (IOException | GeneralSecurityException e) {
            log.error("liste de révocation inutilisable", e);
            return "liste de révocation inutilisable";
        }
    }

    private X509CRL currentList() throws IOException, GeneralSecurityException {
        Path path = Path.of(listFile);
        FileTime modified = Files.getLastModifiedTime(path);
        Loaded current = loaded;
        if (current == null || !current.modified().equals(modified)) {
            current = new Loaded(modified, read(path));
            loaded = current;
        }
        Date next = current.list().getNextUpdate();
        if (next != null && next.before(new Date())) throw new GeneralSecurityException("liste de révocation périmée");
        return current.list();
    }

    private X509CRL read(Path path) throws IOException, GeneralSecurityException {
        CertificateFactory factory = CertificateFactory.getInstance("X.509");
        X509CRL list;
        try (InputStream in = Files.newInputStream(path)) {
            list = (X509CRL) factory.generateCRL(in);
        }
        try (InputStream in = Files.newInputStream(Path.of(authorityFile))) {
            for (Certificate authority : factory.generateCertificates(in)) {
                try {
                    list.verify(((X509Certificate) authority).getPublicKey());
                    return list;
                } catch (GeneralSecurityException other) {
                    // pendant une rotation, la liste est signée par l'une des deux autorités
                }
            }
        }
        throw new GeneralSecurityException("liste de révocation non signée par une autorité connue");
    }
}
