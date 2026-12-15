package com.reloop.common.entity;

/**
 * Horloge de la BASE pour les horodatages d'un changement d'état. Avant la migration JPA, ces colonnes étaient écrites par `now()` dans le SQL : le début de la
 * transaction, sur l'horloge de PostgreSQL, la même que `created_at`, `updated_at` ou les valeurs par défaut, et la MÊME pour toutes les instances d'un service (voir
 * docker-compose.replicas.yml). Une horloge applicative donnerait un instant légèrement différent, et des instances aux horloges décalées pourraient écrire une date
 * antérieure à une autre colonne de la même ligne (ex. certified_at < received_at) ou changer l'ordre de certification utilisé par repairs-service.
 *
 * Usage : `@ColumnTransformer(write = DatabaseClock.WRITE)` sur la colonne. La valeur Java de l'attribut ne sert que de MARQUEUR (non nul = « horodater maintenant »,
 * nul = « pas d'horodatage ») ; ce qui est écrit est `now()` de la base. Les lectures passent par des projections relues en base, jamais par cette valeur Java.
 */
public final class DatabaseClock {
    /** Expression d'écriture : l'horodatage est `now()` de la base si l'attribut est renseigné, NULL sinon (un seul paramètre `?`, exigé par Hibernate). */
    public static final String WRITE = "CASE WHEN CAST(? AS timestamptz) IS NULL THEN NULL ELSE now() END";

    private DatabaseClock() {}
}
