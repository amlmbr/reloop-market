package com.reloop.flink;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.Timestamp;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Lecture de l'instantané publié par la couche batch (job Spark {@code snapshot.py}) : offsets de coupure, clés connues et, à la demande, le niveau de départ d'une clé.
 * Les trois tables sont remplacées par le batch dans UNE transaction ; la lecture des offsets et des clés se fait dans une transaction de lecture unique
 * pour ne jamais mélanger deux instantanés.
 */
public final class SnapshotRepository implements BaselineProvider {

    /** Instantané complet vu au démarrage du job. */
    public record Snapshot(String id, String topic, Map<Integer, Long> cutOffsets, List<StockMovement> bootstrap) {
    }

    private final String url;
    private final String user;
    private final String password;
    private transient Connection connection;
    private transient PreparedStatement byKey;

    public SnapshotRepository(String url, String user, String password) {
        this.url = url;
        this.user = user;
        this.password = password;
    }

    /** Lit l'instantané ; {@code null} s'il n'en existe aucun (le job refuse alors de démarrer : un stock calculé sans lui serait faux). */
    public Snapshot loadSnapshot() throws Exception {
        try (Connection c = DriverManager.getConnection(url, user, password)) {
            c.setAutoCommit(false);
            c.setTransactionIsolation(Connection.TRANSACTION_REPEATABLE_READ);
            c.setReadOnly(true);
            String id;
            String topic;
            try (PreparedStatement ps = c.prepareStatement("SELECT snapshot_id, topic FROM stock_snapshot_meta WHERE id = 1"); ResultSet rs = ps.executeQuery()) {
                if (!rs.next()) {
                    return null;
                }
                id = rs.getString(1);
                topic = rs.getString(2);
            }
            Map<Integer, Long> cut = new LinkedHashMap<>();
            try (PreparedStatement ps = c.prepareStatement("SELECT partition_id, next_offset FROM stock_snapshot_cut ORDER BY partition_id"); ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    cut.put(rs.getInt(1), rs.getLong(2));
                }
            }
            List<StockMovement> bootstrap = new ArrayList<>();
            try (PreparedStatement ps = c.prepareStatement("SELECT product_id, warehouse_id, last_event_at FROM stock_snapshot ORDER BY product_id, warehouse_id"); ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    long product = rs.getLong(1);
                    long warehouse = rs.getLong(2);
                    Timestamp at = rs.getTimestamp(3);
                    // Mouvement de valeur nulle : force l'ÉVALUATION de la règle pour cette clé même si aucun événement récent ne la touche (le niveau de départ est chargé à la volée)
                    bootstrap.add(new StockMovement("snapshot:" + id + ":" + product + ":" + warehouse, at.getTime(), product, warehouse, 0, 0));
                }
            }
            c.commit();
            return new Snapshot(id, topic, cut, bootstrap);
        }
    }

    @Override
    public void open() throws Exception {
        connection = DriverManager.getConnection(url, user, password);
        byKey = connection.prepareStatement("SELECT on_hand, reserved, last_event_at FROM stock_snapshot WHERE product_id = ? AND warehouse_id = ?");
    }

    @Override
    public Baseline load(long productId, long warehouseId) throws Exception {
        byKey.setLong(1, productId);
        byKey.setLong(2, warehouseId);
        try (ResultSet rs = byKey.executeQuery()) {
            return rs.next() ? new Baseline(rs.getLong(1), rs.getLong(2), rs.getTimestamp(3).getTime()) : Baseline.ZERO;
        }
    }

    @Override
    public void close() throws Exception {
        if (byKey != null) {
            byKey.close();
        }
        if (connection != null) {
            connection.close();
        }
    }
}
