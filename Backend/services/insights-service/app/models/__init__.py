"""Modèles SQLAlchemy du schéma `analytics` (l'équivalent de entity/ côté Java).

Ils décrivent les tables créées par les migrations Alembic (../../alembic) ; tests/integration/db/test_python_models.py vérifie qu'ils
correspondent à la base réelle. Les dépôts (app/repositories) écrivent du SQL explicite, comme les services Java.
"""
from typing import Optional
import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Computed, DateTime, Index, Integer, PrimaryKeyConstraint, Text, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    pass


class Alerts(Base):
    __tablename__ = 'alerts'
    __table_args__ = (
        CheckConstraint("alert_type = ANY (ARRAY['LOW_STOCK'::text, 'WAREHOUSE_SATURATION'::text, 'PAYMENT_FAILURE'::text, 'ORDER_SPIKE'::text])", name='alerts_alert_type_check'),
        CheckConstraint("severity = ANY (ARRAY['INFO'::text, 'WARNING'::text, 'CRITICAL'::text])", name='alerts_severity_check'),
        PrimaryKeyConstraint('alert_key', name='alerts_pkey'),
        Index('alerts_active_idx', 'raised_at', postgresql_where='active'),
        {'comment': 'Alertes calculées par le pipeline ; active=false quand la '
                'condition a disparu.',
     'schema': 'analytics'}
    )

    alert_key: Mapped[str] = mapped_column(Text, primary_key=True)
    alert_type: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    raised_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    last_seen_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    subject: Mapped[Optional[str]] = mapped_column(Text)


class IngestOffsets(Base):
    __tablename__ = 'ingest_offsets'
    __table_args__ = (
        CheckConstraint('next_offset >= 0', name='ingest_offsets_next_offset_check'),
        CheckConstraint('partition_id >= 0', name='ingest_offsets_partition_id_check'),
        PrimaryKeyConstraint('topic', 'partition_id', name='ingest_offsets_pkey'),
        {'comment': 'Prochain offset à ingérer par partition ; monotone (upsert '
                'GREATEST) donc idempotent si un lot est rejoué.',
     'schema': 'analytics'}
    )

    topic: Mapped[str] = mapped_column(Text, primary_key=True)
    partition_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    next_offset: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))


class PaymentsByMinute(Base):
    __tablename__ = 'payments_by_minute'
    __table_args__ = (
        CheckConstraint('declined >= 0', name='payments_by_minute_declined_check'),
        CheckConstraint('succeeded >= 0', name='payments_by_minute_succeeded_check'),
        CheckConstraint('succeeded_cents >= 0', name='payments_by_minute_succeeded_cents_check'),
        PrimaryKeyConstraint('window_start', name='payments_by_minute_pkey'),
        {'schema': 'analytics'}
    )

    window_start: Mapped[datetime.datetime] = mapped_column(DateTime(True), primary_key=True)
    succeeded: Mapped[int] = mapped_column(Integer, nullable=False)
    declined: Mapped[int] = mapped_column(Integer, nullable=False)
    succeeded_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))


class PipelineStatus(Base):
    __tablename__ = 'pipeline_status'
    __table_args__ = (
        PrimaryKeyConstraint('pipeline', name='pipeline_status_pkey'),
        {'comment': 'Dernier lot traité par chaque requête de streaming : fraîcheur et '
                'compteurs (valides, invalides, doublons, retards).',
     'schema': 'analytics'}
    )

    pipeline: Mapped[str] = mapped_column(Text, primary_key=True)
    last_batch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    processed_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    events_valid: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
    events_invalid: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
    events_duplicate: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
    events_late: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
    last_event_time: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    heartbeat_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True), comment="Dernier signe de vie de la requête (listener Spark) ; last_batch_id = -1 tant qu'aucun lot n'a traité de données.")


class SalesByMinute(Base):
    __tablename__ = 'sales_by_minute'
    __table_args__ = (
        CheckConstraint('items >= 0', name='sales_by_minute_items_check'),
        CheckConstraint('orders >= 0', name='sales_by_minute_orders_check'),
        CheckConstraint('revenue_cents >= 0', name='sales_by_minute_revenue_cents_check'),
        PrimaryKeyConstraint('window_start', name='sales_by_minute_pkey'),
        {'comment': 'Commandes créées par minute (temps événementiel UTC), issues des '
                'événements order.created dédupliqués.',
     'schema': 'analytics'}
    )

    window_start: Mapped[datetime.datetime] = mapped_column(DateTime(True), primary_key=True)
    orders: Mapped[int] = mapped_column(Integer, nullable=False)
    revenue_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    items: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))


class StockLevels(Base):
    __tablename__ = 'stock_levels'
    __table_args__ = (
        PrimaryKeyConstraint('product_id', 'warehouse_id', name='stock_levels_pkey'),
        {'comment': 'Stock reconstruit depuis les deltas stock.movement ; available = '
                'on_hand - reserved (colonne générée).',
     'schema': 'analytics'}
    )

    product_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    warehouse_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    on_hand: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved: Mapped[int] = mapped_column(Integer, nullable=False)
    last_event_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    available: Mapped[Optional[int]] = mapped_column(Integer, Computed('(on_hand - reserved)', persisted=True))
