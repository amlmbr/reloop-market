"""Accès en LECTURE au schéma analytics. Aucune table d'un autre service n'est lue : seules les projections du pipeline le sont."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

ALERT_TYPES = ("LOW_STOCK", "WAREHOUSE_SATURATION", "PAYMENT_FAILURE", "ORDER_SPIKE", "CART_ABANDONED")


@dataclass
class Snapshot:
    """Chiffres bruts de la fenêtre demandée + état du pipeline (fraîcheur)."""
    orders: int
    order_value_cents: int
    pay_succeeded: int
    pay_declined: int
    pay_succeeded_cents: int
    low_stock_alerts: int
    sales_updated_at: datetime | None
    pipeline: dict[str, dict]


class Repository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def _rows(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with self.pool.connection() as c, c.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    def ping(self) -> bool:
        with self.pool.connection() as c:
            c.execute("SELECT 1")
        return True

    def pipeline_status(self) -> dict[str, dict]:
        return {r["pipeline"]: r for r in self._rows(
            "SELECT pipeline, last_batch_id, last_event_time, processed_at, heartbeat_at, events_valid, events_invalid, events_duplicate, events_late FROM pipeline_status")}

    def ingest_offsets(self) -> list[dict]:
        return self._rows("SELECT topic, partition_id, next_offset FROM ingest_offsets ORDER BY topic, partition_id")

    def snapshot(self, start: datetime, end: datetime) -> Snapshot:
        s = self._rows("SELECT coalesce(sum(orders),0) AS orders, coalesce(sum(revenue_cents),0) AS value, max(updated_at) AS upd "
                       "FROM sales_by_minute WHERE window_start >= %s AND window_start < %s", (start, end))[0]
        p = self._rows("SELECT coalesce(sum(succeeded),0) AS ok, coalesce(sum(declined),0) AS ko, coalesce(sum(succeeded_cents),0) AS cents "
                       "FROM payments_by_minute WHERE window_start >= %s AND window_start < %s", (start, end))[0]
        low = self._rows("SELECT count(*) AS n FROM alerts WHERE alert_type = 'LOW_STOCK' AND active")[0]["n"]
        return Snapshot(int(s["orders"]), int(s["value"]), int(p["ok"]), int(p["ko"]), int(p["cents"]), int(low), s["upd"], self.pipeline_status())

    def low_stock_lines(self, limit: int = 20) -> list[dict]:
        """Lignes dont une alerte LOW_STOCK est ACTIVE (la décision « bas » appartient au pipeline, pas à ce service)."""
        return self._rows("""SELECT s.product_id, s.warehouse_id, s.on_hand, s.reserved, s.available FROM stock_levels s
                             JOIN alerts a ON a.alert_key = 'LOW_STOCK:' || s.product_id || ':' || s.warehouse_id AND a.active
                             ORDER BY s.available, s.product_id LIMIT %s""", (limit,))

    def sales_series(self, start: datetime, end: datetime) -> list[dict]:
        return self._rows("SELECT date_trunc('hour', window_start) AS hour, sum(orders)::int AS orders, sum(revenue_cents)::bigint AS revenue_cents "
                          "FROM sales_by_minute WHERE window_start >= %s AND window_start < %s GROUP BY 1 ORDER BY 1", (start, end))

    def alerts(self, kind: str | None, limit: int = 100) -> list[dict]:
        sql = ("SELECT alert_key AS id, alert_type AS type, severity, raised_at, message, subject FROM alerts WHERE active "
               + ("AND alert_type = %s " if kind else "") + "ORDER BY raised_at DESC LIMIT %s")
        return self._rows(sql, (kind, limit) if kind else (limit,))
