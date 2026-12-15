package com.reloop.common.service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.function.Supplier;

import com.reloop.common.dto.Linked;
import com.reloop.common.exception.ApiException;
import com.reloop.common.repository.IdempotencyKeyRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.json.JsonMapper;

/**
 * Idempotence par (scope, acteur, clé) avec empreinte SHA-256 du corps canonique.
 *  - même clé + même corps  => même résultat (rejeu : réponse stockée, en-tête Idempotent-Replay)
 *  - même clé + corps différent => 409 IDEMPOTENCY_KEY_REUSED
 * {@link #execute} fait tout dans UNE transaction locale (clé + effet métier atomiques) : adapté à inventory et payment.
 * {@link #begin}/{@link #complete} sont fournis pour un flux en plusieurs étapes (Saga d'orders-service).
 */
@Service
@RequiredArgsConstructor
public class IdempotencyService {
    public enum Kind { NEW, REPLAY, IN_PROGRESS }

    public record Begin(Kind kind, Integer status, String body) {}
    public record Result<T>(int status, T body) {}

    private final IdempotencyKeyRepository keys;
    private final JsonMapper mapper;
    private final TransactionTemplate tx;

    public String hash(Object requestBody) {
        try {
            Object canonical = canonicalize(mapper.convertValue(requestBody, Object.class));
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(mapper.writeValueAsString(canonical).getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (java.security.NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    @SuppressWarnings("unchecked")
    private static Object canonicalize(Object o) {
        if (o instanceof Map<?, ?> m) {
            Map<String, Object> sorted = new TreeMap<>();
            m.forEach((k, v) -> sorted.put(String.valueOf(k), canonicalize(v)));
            return sorted;
        }
        if (o instanceof List<?> l) return l.stream().map(IdempotencyService::canonicalize).toList();
        return o;
    }

    /** Les clés valent 24 h (expires_at) : les lignes périmées sont supprimées, sinon la table grossit sans fin. */
    @Scheduled(fixedDelayString = "${reloop.idempotency.purge-delay-ms:600000}", initialDelayString = "${reloop.idempotency.purge-initial-delay-ms:30000}")
    public int purgeExpired() {
        return tx.execute(st -> keys.purgeExpired());
    }

    public Begin begin(String scope, String actor, String key, Object requestBody) {
        String hash = hash(requestBody);
        // Une clé périmée mais pas encore purgée ne compte plus : même règle avant et après le passage du nettoyage.
        keys.deleteExpired(scope, actor, key);
        if (keys.insertIfAbsent(scope, actor, key, hash) == 1) return new Begin(Kind.NEW, null, null);
        IdempotencyKeyRepository.Stored row = keys.find(scope, actor, key).orElseThrow();
        if (!hash.equals(row.getRequestHash())) {
            throw new ApiException(409, "IDEMPOTENCY_KEY_REUSED", "cette Idempotency-Key a déjà servi pour une requête différente");
        }
        if ("COMPLETED".equals(row.getState())) return new Begin(Kind.REPLAY, row.getResponseStatus(), row.getResponseBody());
        return new Begin(Kind.IN_PROGRESS, null, row.getResponseBody());
    }

    /** Abandonne une clé encore IN_PROGRESS (échec avant tout effet métier) pour que la requête puisse être rejouée. */
    public void release(String scope, String actor, String key) {
        keys.releaseInProgress(scope, actor, key);
    }

    /** Mémorise un résultat partiel (ex. identifiant de la commande créée) sans clore la clé : permet de reprendre après un crash. */
    public void checkpoint(String scope, String actor, String key, Object partialBody) {
        keys.checkpoint(scope, actor, key, mapper.writeValueAsString(partialBody));
    }

    public void complete(String scope, String actor, String key, int status, Object body) {
        keys.complete(scope, actor, key, status, mapper.writeValueAsString(body));
    }

    /** Opération locale idempotente : l'échec (exception) annule aussi l'enregistrement de la clé, la requête reste rejouable. */
    public <T> ResponseEntity<String> execute(String scope, String actor, String key, Object requestBody, Supplier<Result<T>> op) {
        return tx.execute(st -> {
            Begin b = begin(scope, actor, key, requestBody);
            if (b.kind() == Kind.REPLAY) {
                return ResponseEntity.status(200).contentType(MediaType.APPLICATION_JSON).header("Idempotent-Replay", "true").body(b.body());
            }
            if (b.kind() == Kind.IN_PROGRESS) {
                throw new ApiException(409, "REQUEST_IN_PROGRESS", "une requête avec cette clé est en cours de traitement");
            }
            Result<T> r = op.get();
            String json = mapper.writeValueAsString(r.body());
            keys.complete(scope, actor, key, r.status(), json);
            var response = ResponseEntity.status(r.status()).contentType(MediaType.APPLICATION_JSON);
            if (r.status() == 201 && r.body() instanceof Linked created) response.header(HttpHeaders.LOCATION, created.selfHref());
            return response.body(json);
        });
    }
}
