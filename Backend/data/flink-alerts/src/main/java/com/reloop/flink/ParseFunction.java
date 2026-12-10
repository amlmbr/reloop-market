package com.reloop.flink;

import org.apache.flink.configuration.Configuration;
import org.apache.flink.metrics.Counter;
import org.apache.flink.streaming.api.functions.ProcessFunction;
import org.apache.flink.util.Collector;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Transforme les messages bruts du topic en mouvements de stock. Les événements d'un autre type sont comptés et écartés ; les événements illisibles sont comptés
 * et journalisés AU PLUS une fois sur cent (jamais leur contenu : il peut contenir des données personnelles) pour ne pas noyer les journaux en cas de flot.
 */
public class ParseFunction extends ProcessFunction<String, StockMovement> {

    private static final Logger LOG = LoggerFactory.getLogger(ParseFunction.class);
    private transient Counter ignored;
    private transient Counter malformed;

    @Override
    public void open(Configuration parameters) {
        ignored = getRuntimeContext().getMetricGroup().counter("ignored_events");
        malformed = getRuntimeContext().getMetricGroup().counter("malformed_events");
    }

    @Override
    public void processElement(String value, Context ctx, Collector<StockMovement> out) {
        StockEventParser.Parsed p = StockEventParser.parse(value);
        switch (p.kind()) {
            case STOCK -> out.collect(p.movement());
            case IGNORED -> ignored.inc();
            case MALFORMED -> {
                malformed.inc();
                if (malformed.getCount() % 100 == 1) {
                    LOG.warn("événement de stock illisible écarté ({} au total) : {}", malformed.getCount(), p.reason());
                }
            }
        }
    }
}
