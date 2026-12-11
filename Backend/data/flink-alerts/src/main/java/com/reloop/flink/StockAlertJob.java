package com.reloop.flink;

import org.apache.flink.api.common.eventtime.WatermarkStrategy;
import org.apache.flink.api.common.serialization.SimpleStringSchema;
import org.apache.flink.connector.jdbc.JdbcConnectionOptions;
import org.apache.flink.connector.jdbc.JdbcExecutionOptions;
import org.apache.flink.connector.jdbc.JdbcSink;
import org.apache.flink.connector.kafka.source.KafkaSource;
import org.apache.flink.connector.kafka.source.enumerator.initializer.OffsetsInitializer;
import org.apache.flink.streaming.api.CheckpointingMode;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.kafka.clients.consumer.OffsetResetStrategy;
import org.apache.kafka.common.TopicPartition;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.HashMap;
import java.util.Map;

/**
 * Job Flink des alertes de stock bas (ADR-034).
 *
 * <pre>
 *   instantané batch (PostgreSQL) ─► offsets de coupure + clés ─┐
 *   Kafka reloop.inventory.events (à partir de la coupure) ─────┴► ParseFunction ─► keyBy(référence:entrepôt) ─► LowStockFunction ─► puits JDBC ─► write_alert_p('FLINK', …)
 * </pre>
 *
 * Contrat de consolidation avec la couche batch : Kafka ne garde que quelques jours d'événements, donc le niveau de départ de chaque clé vient de l'instantané calculé par Spark
 * depuis {@code curated} (historique complet), et la lecture de Kafka repart EXACTEMENT des offsets de coupure de cet instantané : aucun mouvement compté deux fois ni oublié.
 * Si ces offsets ont expiré, Kafka refuse la lecture et le job s'arrête bruyamment : il faut republier l'instantané (jamais de calcul silencieusement faux).
 * Sans instantané, le job refuse de démarrer. L'état (niveaux, identifiants vus) et les positions de lecture sont sauvegardés ensemble par les points de contrôle.
 * La base décide si l'écriture va dans {@code alerts} (Flink propriétaire de la règle) ou {@code alerts_shadow} : ce job ne sait pas, et n'a pas à savoir, s'il est en shadow.
 * Configuration uniquement par variables d'environnement ; le mot de passe de la base n'est jamais journalisé.
 */
public final class StockAlertJob {

    private StockAlertJob() {
    }

    public static void main(String[] args) throws Exception {
        String bootstrap = env("KAFKA_BOOTSTRAP", "kafka:9092");
        String topic = env("KAFKA_TOPIC", "reloop.inventory.events");
        String group = env("KAFKA_GROUP", "flink-alerts-low-stock");
        int threshold = Integer.parseInt(env("LOW_STOCK_UNITS", "5"));
        long checkpointMs = Long.parseLong(env("CHECKPOINT_INTERVAL_MS", "10000"));
        int parallelism = Integer.parseInt(env("JOB_PARALLELISM", "2"));
        String url = "jdbc:postgresql://" + env("PG_HOST", "postgres") + ":" + env("PG_PORT", "5432") + "/" + env("PG_DATABASE", "reloop");
        String user = env("PG_USER", "analytics_writer");
        String password = System.getenv("PG_ANALYTICS_WRITER_PASSWORD");
        if (password == null || password.isEmpty()) {
            throw new IllegalStateException("PG_ANALYTICS_WRITER_PASSWORD absent : le job n'écrit jamais sans identifiants (aucune valeur par défaut)");
        }

        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
        env.setParallelism(parallelism);
        env.enableCheckpointing(checkpointMs, CheckpointingMode.EXACTLY_ONCE);

        SnapshotRepository repository = new SnapshotRepository(url, user, password);
        SnapshotRepository.Snapshot snapshot = requireSnapshot(repository.loadSnapshot(), topic);
        Map<TopicPartition, Long> start = new HashMap<>();
        snapshot.cutOffsets().forEach((partition, offset) -> start.put(new TopicPartition(topic, partition), offset));

        KafkaSource<String> source = KafkaSource.<String>builder()
                .setBootstrapServers(bootstrap)
                .setTopics(topic)
                .setGroupId(group)
                // Départ exact aux offsets de coupure ; NONE : si un offset a expiré, la lecture ÉCHOUE au lieu de sauter silencieusement des événements
                .setStartingOffsets(OffsetsInitializer.offsets(start, OffsetResetStrategy.NONE))
                .setValueOnlyDeserializer(new SimpleStringSchema())
                .setProperty("partition.discovery.interval.ms", "30000")
                .build();

        DataStream<StockMovement> fromKafka = env
                .fromSource(source, WatermarkStrategy.noWatermarks(), "kafka-inventory-events")
                .process(new ParseFunction()).name("parse-stock-events");
        // Évaluation initiale : chaque clé de l'instantané passe une fois dans la règle, même si aucun événement récent ne la touche.
        // Instantané SANS clé (installation neuve : aucun mouvement de stock n'existe encore) : il n'y a rien à réévaluer, et Flink refuse une collection vide
        // (« Collection must not be empty ») ; le job lit alors seulement Kafka, depuis les offsets de coupure.
        DataStream<StockMovement> input = hasBaseline(snapshot.bootstrap())
                ? fromKafka.union(env.fromData(snapshot.bootstrap()).name("snapshot-keys"))
                : fromKafka;

        DataStream<AlertRecord> alerts = input
                .keyBy(StockMovement::key)
                .process(new LowStockFunction(threshold, repository)).name("low-stock-rule");

        alerts.addSink(JdbcSink.sink(
                "CALL write_alert_p(?, ?, ?, ?, ?, ?, ?, ?)",
                (ps, a) -> {
                    ps.setString(1, "FLINK");
                    ps.setString(2, a.alertKey);
                    ps.setString(3, a.alertType);
                    ps.setString(4, a.severity);
                    ps.setString(5, a.subject);
                    ps.setString(6, a.message);
                    ps.setTimestamp(7, Timestamp.from(Instant.ofEpochMilli(a.raisedAtMillis)));
                    ps.setBoolean(8, a.active);
                },
                JdbcExecutionOptions.builder().withBatchSize(100).withBatchIntervalMs(200).withMaxRetries(3).build(),
                new JdbcConnectionOptions.JdbcConnectionOptionsBuilder()
                        .withUrl(url).withDriverName("org.postgresql.Driver").withUsername(user).withPassword(password).build()
        )).name("alerts-via-write_alert_p");

        env.execute("reloop-flink-low-stock");
    }

    /** Vrai s'il y a des clés de départ à réévaluer ; faux pour un instantané vide (première installation). */
    static boolean hasBaseline(java.util.Collection<?> baseline) {
        return baseline != null && !baseline.isEmpty();
    }

    /**
     * Garde du contrat de consolidation : sans instantané valide pour ce topic, le job REFUSE de démarrer. Calculer le niveau de stock depuis Kafka seul donnerait un résultat
     * faux pour toute référence ayant des mouvements plus anciens que la rétention : mieux vaut un arrêt explicite qu'une alerte fausse.
     */
    static SnapshotRepository.Snapshot requireSnapshot(SnapshotRepository.Snapshot snapshot, String topic) {
        if (snapshot == null) {
            throw new IllegalStateException("aucun instantané de stock publié : lancer d'abord `docker compose --profile batch run --rm spark-snapshot` "
                    + "(sans lui, le niveau de stock calculé depuis Kafka seul serait faux pour toute référence ayant des mouvements plus anciens)");
        }
        if (!topic.equals(snapshot.topic())) {
            throw new IllegalStateException("l'instantané porte sur le topic " + snapshot.topic() + ", pas sur " + topic);
        }
        if (snapshot.cutOffsets().isEmpty()) {
            throw new IllegalStateException("l'instantané " + snapshot.id() + " n'a aucun offset de coupure : il est inutilisable");
        }
        return snapshot;
    }

    private static String env(String name, String fallback) {
        String v = System.getenv(name);
        return v == null || v.isBlank() ? fallback : v;
    }
}
