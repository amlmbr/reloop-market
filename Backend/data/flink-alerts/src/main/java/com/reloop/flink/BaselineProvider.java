package com.reloop.flink;

import java.io.Serializable;

/**
 * Accès au niveau de départ d'une clé. Interface (et non appel direct à la base) pour que la règle soit testable sans base, et pour que Flink puisse la
 * sérialiser vers les tâches : l'implémentation réelle ouvre sa connexion à l'exécution, jamais à la construction du job.
 */
public interface BaselineProvider extends Serializable {

    /** Ouvre les ressources (connexion) dans la tâche ; appelé une fois par sous-tâche. */
    default void open() throws Exception {
    }

    /** Niveau de départ de la clé ; {@link Baseline#ZERO} si l'instantané ne la connaît pas. */
    Baseline load(long productId, long warehouseId) throws Exception;

    default void close() throws Exception {
    }
}
