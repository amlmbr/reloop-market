"""Modèles SQLAlchemy du schéma `analytics` (l'équivalent de entity/ côté Java).

Ils décrivent les tables créées par les migrations Alembic (../../alembic) ; tests/integration/db/test_python_models.py vérifie qu'ils
correspondent à la base réelle. Les dépôts (app/repositories) écrivent du SQL explicite, comme les services Java.
"""
from typing import Optional
import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Computed, Date, DateTime, ForeignKeyConstraint, Identity, Index, Integer, LargeBinary, PrimaryKeyConstraint, SmallInteger, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    pass


class Alerts(Base):
    __tablename__ = 'alerts'
    __table_args__ = (
        CheckConstraint("alert_type = ANY (ARRAY['LOW_STOCK'::text, 'WAREHOUSE_SATURATION'::text, 'PAYMENT_FAILURE'::text, 'ORDER_SPIKE'::text, 'CART_ABANDONED'::text])", name='alerts_alert_type_check'),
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


class AlertIncidents(Base):
    __tablename__ = 'alert_incidents'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='alert_incidents_pkey'),
        Index('alert_incidents_one_open_idx', 'alert_key', postgresql_where='(resolved_at IS NULL)', unique=True),
        Index('alert_incidents_opened_idx', 'opened_at'),
        Index('alert_incidents_state_idx', 'handling_state', 'resolved_at'),
        {'comment': 'Un incident par apparition d\'une condition d\'alerte : condition active/résolue (moteur) et traitement humain (équipe), jamais confondus.', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    alert_key: Mapped[str] = mapped_column(Text, nullable=False)
    alert_type: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    engine: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'SPARK'::text"))
    event_time: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    opened_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    last_occurrence_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    occurrences: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    handling_state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'UNACKNOWLEDGED'::text"))
    dismissed_while_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    reminders_sent: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    version: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
    subject: Mapped[Optional[str]] = mapped_column(Text)
    resolved_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    assignee: Mapped[Optional[str]] = mapped_column(Text)
    team: Mapped[Optional[str]] = mapped_column(Text)
    deferred_until: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    dismissed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    dismissed_by: Mapped[Optional[str]] = mapped_column(Text)
    dismissed_reason: Mapped[Optional[str]] = mapped_column(Text)
    last_reminder_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))


class AlertEvents(Base):
    __tablename__ = 'alert_events'
    __table_args__ = (
        ForeignKeyConstraint(['incident_id'], ['analytics.alert_incidents.id'], name='alert_events_incident_id_fkey'),
        PrimaryKeyConstraint('id', name='alert_events_pkey'),
        Index('alert_events_incident_idx', 'incident_id', 'occurred_at', 'id'),
        {'comment': 'Historique ajout seulement : transitions de la condition, actions humaines, commentaires, rappels.', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    incident_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    actor_role: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    comment: Mapped[Optional[str]] = mapped_column(Text)


class AlertSubscriptions(Base):
    __tablename__ = 'alert_subscriptions'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='alert_subscriptions_pkey'),
        UniqueConstraint('team', 'email', name='alert_subscriptions_team_email_key'),
        {'comment': 'Correspondance équipe -> adresse -> types et sévérité minimale ; seules des adresses validées et fournies, jamais « tous les utilisateurs ».', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    team: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    min_severity: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'WARNING'::text"))
    notify_resolution: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    alert_types: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text()))
    remind_after_min: Mapped[Optional[int]] = mapped_column(Integer)


class NotificationOutbox(Base):
    __tablename__ = 'notification_outbox'
    __table_args__ = (
        ForeignKeyConstraint(['incident_id'], ['analytics.alert_incidents.id'], name='notification_outbox_incident_id_fkey'),
        ForeignKeyConstraint(['subscription_id'], ['analytics.alert_subscriptions.id'], name='notification_outbox_subscription_id_fkey'),
        PrimaryKeyConstraint('id', name='notification_outbox_pkey'),
        UniqueConstraint('notification_key', name='notification_outbox_notification_key_key'),
        Index('notification_outbox_due_idx', 'next_attempt_at', postgresql_where="(status = ANY (ARRAY['PENDING'::text, 'UNCERTAIN'::text]))"),
        {'comment': 'File durable des e-mails à émettre : écrite dans la transaction du moteur, vidée par le worker. SMTP seul ne garantit pas la réception : UNCERTAIN = acceptation incertaine (doublon possible, signalé).', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    notification_key: Mapped[str] = mapped_column(Text, nullable=False)
    incident_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    subscription_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    transition: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'EMAIL'::text"))
    recipient: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'PENDING'::text"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    next_attempt_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    last_error: Mapped[Optional[str]] = mapped_column(Text)
    transport: Mapped[Optional[str]] = mapped_column(Text)
    sending_since: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    sent_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))


class AlertRuleEngines(Base):
    __tablename__ = 'alert_rule_engines'
    __table_args__ = (
        CheckConstraint("owner_engine = ANY (ARRAY['SPARK'::text, 'FLINK'::text])", name='alert_rule_engines_owner_engine_check'),
        PrimaryKeyConstraint('alert_type', name='alert_rule_engines_pkey'),
        {'comment': 'Un seul moteur PROPRIÉTAIRE par règle d\'alerte : il écrit dans alerts ; l\'autre moteur écrit dans alerts_shadow (ADR-034).', 'schema': 'analytics'}
    )

    alert_type: Mapped[str] = mapped_column(Text, primary_key=True)
    owner_engine: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'SPARK'::text"))
    changed_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    changed_by: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'migration'::text"))
    reason: Mapped[Optional[str]] = mapped_column(Text)


class AlertRuleEngineChanges(Base):
    __tablename__ = 'alert_rule_engine_changes'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='alert_rule_engine_changes_pkey'),
        {'comment': 'Historique des bascules de propriété d\'une règle (acteur et motif obligatoires).', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    alert_type: Mapped[str] = mapped_column(Text, nullable=False)
    from_engine: Mapped[str] = mapped_column(Text, nullable=False)
    to_engine: Mapped[str] = mapped_column(Text, nullable=False)
    changed_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    changed_by: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class AlertsShadow(Base):
    __tablename__ = 'alerts_shadow'
    __table_args__ = (
        CheckConstraint("engine = ANY (ARRAY['SPARK'::text, 'FLINK'::text])", name='alerts_shadow_engine_check'),
        CheckConstraint("severity = ANY (ARRAY['INFO'::text, 'WARNING'::text, 'CRITICAL'::text])", name='alerts_shadow_severity_check'),
        PrimaryKeyConstraint('engine', 'alert_key', name='alerts_shadow_pkey'),
        Index('alerts_shadow_type_idx', 'alert_type', 'engine'),
        {'comment': 'Résultat du moteur NON propriétaire de la règle (mode shadow) : aucun incident, aucun e-mail.', 'schema': 'analytics'}
    )

    engine: Mapped[str] = mapped_column(Text, primary_key=True)
    alert_key: Mapped[str] = mapped_column(Text, primary_key=True)
    alert_type: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    raised_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    first_seen_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    last_seen_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    subject: Mapped[Optional[str]] = mapped_column(Text)


class StockSnapshotMeta(Base):
    __tablename__ = 'stock_snapshot_meta'
    __table_args__ = (
        CheckConstraint('id = 1', name='stock_snapshot_meta_id_check'),
        PrimaryKeyConstraint('id', name='stock_snapshot_meta_pkey'),
        {'comment': 'Instantané courant des niveaux de stock publié par la couche batch pour la couche rapide (contrat de consolidation, ADR-034).', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(Text, nullable=False)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    computed_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    curated_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    keys_count: Mapped[int] = mapped_column(Integer, nullable=False)
    events_in_baseline: Mapped[int] = mapped_column(BigInteger, nullable=False)


class StockSnapshotCut(Base):
    __tablename__ = 'stock_snapshot_cut'
    __table_args__ = (
        CheckConstraint('next_offset >= 0', name='stock_snapshot_cut_next_offset_check'),
        PrimaryKeyConstraint('partition_id', name='stock_snapshot_cut_pkey'),
        {'comment': 'Offsets de coupure par partition : premier offset NON compris dans l\'instantané, d\'où la couche rapide repart.', 'schema': 'analytics'}
    )

    partition_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    next_offset: Mapped[int] = mapped_column(BigInteger, nullable=False)


class StockSnapshot(Base):
    __tablename__ = 'stock_snapshot'
    __table_args__ = (
        PrimaryKeyConstraint('product_id', 'warehouse_id', name='stock_snapshot_pkey'),
        {'comment': 'Niveau de départ de chaque (référence, entrepôt) jusqu\'aux offsets de coupure.', 'schema': 'analytics'}
    )

    product_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    warehouse_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    on_hand: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reserved: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_event_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)


class WeeklyRevenueReports(Base):
    __tablename__ = 'weekly_revenue_reports'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='weekly_revenue_reports_pkey'),
        UniqueConstraint('week_start', 'revision', name='weekly_revenue_reports_week_start_revision_key'),
        {'comment': 'Rapport hebdomadaire du chiffre d\'affaires : semaine civile Europe/Paris, révisions numérotées, lié à la version de curated lue (ADR-035).', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    week_start: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    week_label: Mapped[str] = mapped_column(Text, nullable=False)
    tz: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'Europe/Paris'::text"))
    period_start: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    period_end: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    currency: Mapped[str] = mapped_column(Text, nullable=False)
    gross_paid_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    refunds_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    net_cash_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sales_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    paid_orders: Mapped[int] = mapped_column(Integer, nullable=False)
    created_orders: Mapped[int] = mapped_column(Integer, nullable=False)
    declined_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False)
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    calc_version: Mapped[str] = mapped_column(Text, nullable=False)
    curated_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    run_id: Mapped[str] = mapped_column(Text, nullable=False)
    trigger_kind: Mapped[str] = mapped_column(Text, nullable=False)
    computed_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    last_checked_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    last_run_id: Mapped[str] = mapped_column(Text, nullable=False)
    avg_basket_cents: Mapped[Optional[int]] = mapped_column(BigInteger)
    data_fresh_until: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    requested_by: Mapped[Optional[str]] = mapped_column(Text)
    supersedes_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    change_summary: Mapped[Optional[dict]] = mapped_column(JSONB)


class WeeklyReportFiles(Base):
    __tablename__ = 'weekly_report_files'
    __table_args__ = (
        PrimaryKeyConstraint('report_id', 'format', name='weekly_report_files_pkey'),
        {'comment': 'Exports (PDF, CSV, XLSX) d\'une révision de rapport ; empreinte SHA-256 enregistrée.', 'schema': 'analytics'}
    )

    report_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    format: Mapped[str] = mapped_column(Text, primary_key=True)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))


class WeeklyReportRequests(Base):
    __tablename__ = 'weekly_report_requests'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='weekly_report_requests_pkey'),
        {'comment': 'Demandes de relance autorisées, relevées par un DAG Airflow ; une seule demande en cours par semaine.', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    week_start: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    requested_by: Mapped[str] = mapped_column(Text, nullable=False)
    requested_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'PENDING'::text"))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    dag_run_id: Mapped[Optional[str]] = mapped_column(Text)
    report_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    outcome: Mapped[Optional[str]] = mapped_column(Text)
    lease_until: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))


class WeeklyReportNotifications(Base):
    __tablename__ = 'weekly_report_notifications'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='weekly_report_notifications_pkey'),
        UniqueConstraint('report_id', 'recipient', name='weekly_report_notifications_report_id_recipient_key'),
        {'comment': 'Une notification au plus par révision et par destinataire.', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    report_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    recipient: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text)
    sent_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    message_id: Mapped[Optional[str]] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    lease_until: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))


class WeeklyReportPublications(Base):
    __tablename__ = 'weekly_report_publications'
    __table_args__ = (
        PrimaryKeyConstraint('report_id', 'target', name='weekly_report_publications_pkey'),
        {'comment': 'Une ligne par rapport (révision) et par cible Delta : PENDING tant que la table de consommation ne contient pas la ligne, DONE ensuite. Clés stables : rapport/révision et jour.', 'schema': 'analytics'}
    )

    report_id: Mapped[int] = mapped_column(BigInteger, nullable=False, primary_key=True)
    target: Mapped[str] = mapped_column(Text, nullable=False, primary_key=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'PENDING'::text"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    detail: Mapped[Optional[str]] = mapped_column(Text)


class CuratedProgress(Base):
    __tablename__ = 'curated_progress'
    __table_args__ = (
        CheckConstraint('next_offset >= 0', name='curated_progress_next_offset_check'),
        CheckConstraint('partition_id >= 0', name='curated_progress_partition_id_check'),
        PrimaryKeyConstraint('topic', 'partition_id', name='curated_progress_pkey'),
        {'comment': "Front de progression du traitement (raw -> curated/quarantaine) : monotone (GREATEST), donc idempotent si un lot est rejoué. Le snapshot de stock l'exige avant de publier.", 'schema': 'analytics'}
    )

    topic: Mapped[str] = mapped_column(Text, nullable=False, primary_key=True)
    partition_id: Mapped[int] = mapped_column(Integer, nullable=False, primary_key=True)
    next_offset: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))


class IngestGaps(Base):
    __tablename__ = 'ingest_gaps'
    __table_args__ = (
        CheckConstraint('lost_messages > 0', name='ingest_gaps_lost_messages_check'),
        PrimaryKeyConstraint('id', name='ingest_gaps_pkey'),
        {'comment': 'Messages jamais archivés dans raw car supprimés de Kafka avant lecture : irrécupérables depuis ce lac.', 'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    partition_id: Mapped[int] = mapped_column(Integer, nullable=False)
    first_available: Mapped[int] = mapped_column(BigInteger, nullable=False)
    lost_messages: Mapped[int] = mapped_column(BigInteger, nullable=False)
    detected_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    expected_offset: Mapped[Optional[int]] = mapped_column(BigInteger)
    note: Mapped[Optional[str]] = mapped_column(Text)


class PipelineGeneration(Base):
    __tablename__ = 'pipeline_generation'
    __table_args__ = (
        CheckConstraint('id = 1', name='pipeline_generation_id_check'),
        PrimaryKeyConstraint('id', name='pipeline_generation_pkey'),
        {'schema': 'analytics'}
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    generation: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))


class StockSnapshotManifests(Base):
    __tablename__ = 'stock_snapshot_manifests'
    __table_args__ = (
        PrimaryKeyConstraint('snapshot_id', name='stock_snapshot_manifests_pkey'),
        {'schema': 'analytics'}
    )

    snapshot_id: Mapped[str] = mapped_column(Text, primary_key=True)
    manifest: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))


class WarehouseStatus(Base):
    __tablename__ = 'warehouse_status'
    __table_args__ = (
        CheckConstraint('capacity_units > 0', name='warehouse_status_capacity_units_check'),
        CheckConstraint('used_units >= 0', name='warehouse_status_used_units_check'),
        PrimaryKeyConstraint('warehouse_id', name='warehouse_status_pkey'),
        {'comment': 'Dernier état connu de chaque entrepôt d\'après les événements de stock ; saturé = strictement au-dessus de 90 % (calculé par la base, en entiers).', 'schema': 'analytics'}
    )

    warehouse_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    capacity_units: Mapped[int] = mapped_column(BigInteger, nullable=False)
    used_units: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    saturated: Mapped[Optional[bool]] = mapped_column(Boolean, Computed('((used_units * 100) > (capacity_units * 90))', persisted=True))


class AlertRuleOwnership(Base):
    __tablename__ = 'alert_rule_ownership'
    __table_args__ = (
        CheckConstraint("btrim(decided_by) <> ''::text", name='alert_rule_ownership_decided_by_check'),
        CheckConstraint("btrim(rationale) <> ''::text", name='alert_rule_ownership_rationale_check'),
        CheckConstraint("cardinality(eligible_engines) >= 1 AND eligible_engines <@ ARRAY['SPARK'::text, 'FLINK'::text]", name='alert_rule_ownership_eligible_engines_check'),
        CheckConstraint("fallback_engine = ANY (ARRAY['SPARK'::text, 'FLINK'::text])", name='alert_rule_ownership_fallback_engine_check'),
        CheckConstraint("fallback_engine = ANY (eligible_engines)", name='alert_rule_ownership_check'),
        CheckConstraint("responsible_team = ANY (ARRAY['logistics'::text, 'admin'::text, 'catalog_manager'::text, 'analyst'::text, 'sales'::text])", name='alert_rule_ownership_responsible_team_check'),
        ForeignKeyConstraint(['alert_type'], ['analytics.alert_rule_engines.alert_type'], name='alert_rule_ownership_alert_type_fkey'),
        PrimaryKeyConstraint('alert_type', name='alert_rule_ownership_pkey'),
        {'schema': 'analytics'}
    )

    alert_type: Mapped[str] = mapped_column(Text, primary_key=True)
    responsible_team: Mapped[str] = mapped_column(Text, nullable=False)
    eligible_engines: Mapped[list] = mapped_column(ARRAY(Text()), nullable=False)
    fallback_engine: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
