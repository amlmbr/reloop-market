package com.reloop.common.repository;

import java.util.Optional;

import com.reloop.common.entity.IdempotencyKey;
import com.reloop.common.entity.IdempotencyKeyId;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/**
 * Idempotence : les opérations de réservation d'une clé sont des instructions SQL UNIQUES et atomiques (jamais lire puis écrire), pour que deux requêtes
 * concurrentes avec la même clé n'en gagnent pas deux.
 */
public interface IdempotencyKeyRepository extends JpaRepository<IdempotencyKey, IdempotencyKeyId> {

    /** SQL explicite conservé : `INSERT … ON CONFLICT DO NOTHING` est l'arbitre atomique entre deux requêtes simultanées (1 = cette requête a la clé). */
    @Modifying(flushAutomatically = true)
    @Query(value = """
            INSERT INTO idempotency_keys (scope, actor, idem_key, request_hash, state, expires_at)
            VALUES (:scope, :actor, :key, :hash, 'IN_PROGRESS', now() + interval '24 hours') ON CONFLICT DO NOTHING""", nativeQuery = true)
    int insertIfAbsent(@Param("scope") String scope, @Param("actor") String actor, @Param("key") String key, @Param("hash") String hash);

    /** Une clé périmée mais pas encore purgée ne compte plus : même règle avant et après le passage du nettoyage. */
    @Modifying(flushAutomatically = true)
    @Query("DELETE FROM IdempotencyKey k WHERE k.scope = :scope AND k.actor = :actor AND k.key = :key AND k.expiresAt < CURRENT_TIMESTAMP")
    int deleteExpired(@Param("scope") String scope, @Param("actor") String actor, @Param("key") String key);

    @Modifying(flushAutomatically = true)
    @Query("DELETE FROM IdempotencyKey k WHERE k.expiresAt < CURRENT_TIMESTAMP")
    int purgeExpired();

    /** Abandonne une clé encore IN_PROGRESS (échec avant tout effet métier). */
    @Modifying(flushAutomatically = true)
    @Query("DELETE FROM IdempotencyKey k WHERE k.scope = :scope AND k.actor = :actor AND k.key = :key AND k.state = 'IN_PROGRESS'")
    int releaseInProgress(@Param("scope") String scope, @Param("actor") String actor, @Param("key") String key);

    @Modifying(flushAutomatically = true)
    @Query("UPDATE IdempotencyKey k SET k.responseBody = :body WHERE k.scope = :scope AND k.actor = :actor AND k.key = :key AND k.state = 'IN_PROGRESS'")
    int checkpoint(@Param("scope") String scope, @Param("actor") String actor, @Param("key") String key, @Param("body") String body);

    @Modifying(flushAutomatically = true)
    @Query("UPDATE IdempotencyKey k SET k.state = 'COMPLETED', k.responseStatus = :status, k.responseBody = :body WHERE k.scope = :scope AND k.actor = :actor AND k.key = :key")
    int complete(@Param("scope") String scope, @Param("actor") String actor, @Param("key") String key, @Param("status") int status, @Param("body") String body);

    /** Lecture directe en base (projection : jamais le cache de session), car l'état d'une clé peut avoir changé dans une autre transaction. */
    @Query("SELECT k.requestHash AS requestHash, k.state AS state, k.responseStatus AS responseStatus, k.responseBody AS responseBody "
            + "FROM IdempotencyKey k WHERE k.scope = :scope AND k.actor = :actor AND k.key = :key")
    Optional<Stored> find(@Param("scope") String scope, @Param("actor") String actor, @Param("key") String key);

    /** Ce que l'idempotence relit d'une clé existante. */
    interface Stored {
        String getRequestHash();
        String getState();
        Integer getResponseStatus();
        String getResponseBody();
    }
}
