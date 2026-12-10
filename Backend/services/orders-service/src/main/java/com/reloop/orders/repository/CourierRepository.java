package com.reloop.orders.repository;

import java.time.OffsetDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;

import com.reloop.orders.entity.Courier;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Accès SQL à `couriers`. Les transactions sont ouvertes par la couche services. */
@Repository
public class CourierRepository {
    private static final String COLS = "id, identity_issuer, identity_subject, display_name, phone, zones, capacity, active, available, version, updated_at";
    private final JdbcClient jdbc;

    public CourierRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    private static Courier row(java.sql.ResultSet rs, int n) throws java.sql.SQLException {
        java.sql.Array z = rs.getArray(6);
        List<String> zones = z == null ? List.of() : Arrays.asList((String[]) z.getArray());
        return new Courier(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getString(4), rs.getString(5), zones, rs.getInt(7), rs.getBoolean(8), rs.getBoolean(9),
                rs.getLong(10), rs.getObject(11, OffsetDateTime.class));
    }

    public Optional<Courier> find(long id) {
        return jdbc.sql("SELECT " + COLS + " FROM couriers WHERE id = ?").param(id).query(CourierRepository::row).optional();
    }

    /** Verrouille la ligne du livreur : sérialise les affectations concurrentes qui se disputent sa capacité. */
    public Optional<Courier> findForUpdate(long id) {
        return jdbc.sql("SELECT " + COLS + " FROM couriers WHERE id = ? FOR UPDATE").param(id).query(CourierRepository::row).optional();
    }

    public Optional<Courier> findByIdentity(String issuer, String subject) {
        return jdbc.sql("SELECT " + COLS + " FROM couriers WHERE identity_issuer = ? AND identity_subject = ?").params(issuer, subject).query(CourierRepository::row).optional();
    }

    public List<Courier> list() {
        return jdbc.sql("SELECT " + COLS + " FROM couriers ORDER BY display_name, id").query(CourierRepository::row).list();
    }

    /** `zonesLiteral` : littéral de tableau PostgreSQL déjà validé (codes de département), ex. {75,92}. */
    public long insert(String issuer, String subject, String name, String phone, String zonesLiteral, int capacity) {
        return jdbc.sql("""
                INSERT INTO couriers (identity_issuer, identity_subject, display_name, phone, zones, capacity)
                VALUES (?, ?, ?, ?, ?::text[], ?) RETURNING id""").params(issuer, subject, name, phone, zonesLiteral, capacity).query(Long.class).single();
    }

    public int setAvailability(long id, boolean available) {
        return jdbc.sql("UPDATE couriers SET available = ?, version = version + 1, updated_at = now() WHERE id = ? AND active").params(available, id).update();
    }

    public int setActive(long id, boolean active) {
        return jdbc.sql("UPDATE couriers SET active = ?, available = available AND ?, version = version + 1, updated_at = now() WHERE id = ?").params(active, active, id).update();
    }

    /** Missions qui occupent la capacité du livreur. */
    public int load(long courierId) {
        return jdbc.sql("SELECT count(*) FROM shipments WHERE courier_id = ? AND status IN ('ASSIGNED','PICKED_UP','IN_DELIVERY','FAILED_ATTEMPT')")
                .param(courierId).query(Integer.class).single();
    }
}
