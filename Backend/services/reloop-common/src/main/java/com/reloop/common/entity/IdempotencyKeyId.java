package com.reloop.common.entity;

import java.io.Serializable;

import lombok.AccessLevel;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** Clé primaire composite de `idempotency_keys` : (scope, actor, idem_key). */
@Getter
@EqualsAndHashCode
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class IdempotencyKeyId implements Serializable {
    private String scope;
    private String actor;
    private String key;

    public IdempotencyKeyId(String scope, String actor, String key) {
        this.scope = scope;
        this.actor = actor;
        this.key = key;
    }
}
