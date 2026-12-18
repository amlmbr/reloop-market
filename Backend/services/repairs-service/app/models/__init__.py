"""Modèles SQLAlchemy du schéma `repairs` (l'équivalent de entity/ côté Java).

Ils décrivent les tables créées par les migrations Alembic (../../alembic) ; tests/integration/db/test_python_models.py vérifie qu'ils
correspondent à la base réelle. Les dépôts (app/repositories) écrivent du SQL explicite, comme les services Java.
"""
from typing import Optional
import datetime
import uuid

from sqlalchemy import BigInteger, Boolean, CHAR, CheckConstraint, Date, DateTime, ForeignKeyConstraint, Identity, Index, Integer, PrimaryKeyConstraint, Text, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    pass


class IdempotencyKeys(Base):
    __tablename__ = 'idempotency_keys'
    __table_args__ = (
        PrimaryKeyConstraint('scope', 'actor', 'idem_key', name='idempotency_keys_pkey'),
        Index('idempotency_expires_idx', 'expires_at'),
        {'schema': 'repairs'}
    )

    scope: Mapped[str] = mapped_column(Text, primary_key=True)
    actor: Mapped[str] = mapped_column(Text, primary_key=True)
    idem_key: Mapped[str] = mapped_column(Text, primary_key=True)
    request_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)


class OutboxEvents(Base):
    __tablename__ = 'outbox_events'
    __table_args__ = (
        CheckConstraint('schema_version >= 1', name='outbox_events_schema_version_check'),
        PrimaryKeyConstraint('event_id', name='outbox_events_pkey'),
        Index('outbox_unpublished_idx', 'occurred_at', 'event_id', postgresql_where='(published_at IS NULL)'),
        {'schema': 'repairs'}
    )

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    aggregate_type: Mapped[str] = mapped_column(Text, nullable=False)
    aggregate_id: Mapped[str] = mapped_column(Text, nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    publish_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    published_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))


class RepairRequests(Base):
    __tablename__ = 'repair_requests'
    __table_args__ = (
        CheckConstraint("additional_categories <@ ARRAY['PUMP'::text, 'ELECTRONIC_BOARD'::text, 'MOTOR'::text, 'SENSOR'::text, 'ACCESSORY'::text] AND cardinality(additional_categories) <= 3 AND (cardinality(additional_categories) = 0 OR category IS NOT NULL) AND (category IS NULL OR NOT (category = ANY (additional_categories)))", name='repair_additional_categories_valid'),
        CheckConstraint('budget_cents IS NULL OR budget_cents > 0', name='repair_requests_budget_cents_check'),
        CheckConstraint("category IS NULL OR (category = ANY (ARRAY['PUMP'::text, 'ELECTRONIC_BOARD'::text, 'MOTOR'::text, 'SENSOR'::text, 'ACCESSORY'::text]))", name='repair_requests_category_check'),
        CheckConstraint('equipment_serial IS NULL OR length(equipment_serial) <= 80', name='repair_requests_equipment_serial_check'),
        CheckConstraint('length(btrim(created_by)) > 0', name='repair_requests_created_by_check'),
        CheckConstraint("sector IS NULL OR sector ~ '^[A-Z][A-Z0-9_]{1,39}$'::text", name='repair_requests_sector_check'),
        CheckConstraint('length(btrim(equipment_model)) >= 1 AND length(btrim(equipment_model)) <= 120', name='repair_requests_equipment_model_check'),
        CheckConstraint('length(btrim(symptom)) >= 1 AND length(btrim(symptom)) <= 2000', name='repair_requests_symptom_check'),
        CheckConstraint("status <> 'CANCELLED'::text OR cancelled_at IS NOT NULL", name='repair_cancelled_ts'),
        CheckConstraint("status <> 'COMPLETED'::text OR completed_at IS NOT NULL", name='repair_completed_ts'),
        CheckConstraint("status = ANY (ARRAY['SUBMITTED'::text, 'MATCHED'::text, 'NO_MATCH'::text, 'ACCEPTED'::text, 'COMPLETED'::text, 'CANCELLED'::text])", name='repair_status_valid'),
        PrimaryKeyConstraint('id', name='repair_requests_pkey'),
        Index('repair_requests_owner_idx', 'created_by', 'created_at'),
        Index('repair_requests_status_idx', 'status', 'created_at'),
        {'schema': 'repairs'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    requester_label: Mapped[str] = mapped_column(Text, nullable=False)
    equipment_model: Mapped[str] = mapped_column(Text, nullable=False)
    symptom: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'SUBMITTED'::text"))
    version: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    additional_categories: Mapped[list[str]] = mapped_column(ARRAY(Text()), nullable=False, server_default=text("'{}'::text[]"))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    urgency: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'NORMAL'::text"))
    documents: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    due_date: Mapped[Optional[datetime.date]] = mapped_column(Date)
    equipment_serial: Mapped[Optional[str]] = mapped_column(Text)
    category: Mapped[Optional[str]] = mapped_column(Text)
    sector: Mapped[Optional[str]] = mapped_column(Text)
    budget_cents: Mapped[Optional[int]] = mapped_column(Integer)
    match_report: Mapped[Optional[dict]] = mapped_column(JSONB)
    match_error: Mapped[Optional[str]] = mapped_column(Text)
    matched_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    completed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    cancelled_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    repair_events: Mapped[list['RepairEvents']] = relationship('RepairEvents', back_populates='request')
    repair_proposals: Mapped[list['RepairProposals']] = relationship('RepairProposals', back_populates='request')


class RepairEvents(Base):
    __tablename__ = 'repair_events'
    __table_args__ = (
        ForeignKeyConstraint(['request_id'], ['repairs.repair_requests.id'], name='repair_events_request_id_fkey'),
        PrimaryKeyConstraint('id', name='repair_events_pkey'),
        Index('repair_events_request_idx', 'request_id', 'occurred_at', 'id'),
        {'schema': 'repairs'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(start=1, increment=1, minvalue=1, maxvalue=9223372036854775807, cycle=False, cache=1), primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    to_status: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    from_status: Mapped[Optional[str]] = mapped_column(Text)

    request: Mapped['RepairRequests'] = relationship('RepairRequests', back_populates='repair_events')


class RepairProposals(Base):
    __tablename__ = 'repair_proposals'
    __table_args__ = (
        CheckConstraint("grade = ANY (ARRAY['A'::text, 'B'::text, 'C'::text])", name='repair_proposals_grade_check'),
        CheckConstraint("match_type = ANY (ARRAY['EXACT'::text, 'DOCUMENTED'::text])", name='repair_proposals_match_type_check'),
        CheckConstraint('price_cents >= 0', name='repair_proposals_price_cents_check'),
        CheckConstraint('rank >= 1', name='repair_proposals_rank_check'),
        CheckConstraint('score >= 0 AND score <= 100', name='repair_proposals_score_check'),
        CheckConstraint("status <> 'ACCEPTED'::text OR reservation_id IS NOT NULL", name='proposal_accepted_has_reservation'),
        CheckConstraint("status = ANY (ARRAY['PROPOSED'::text, 'ACCEPTED'::text, 'REJECTED'::text, 'UNAVAILABLE'::text, 'SUPERSEDED'::text])", name='proposal_status_valid'),
        ForeignKeyConstraint(['request_id'], ['repairs.repair_requests.id'], name='repair_proposals_request_id_fkey'),
        PrimaryKeyConstraint('id', name='repair_proposals_pkey'),
        Index('repair_proposals_one_accepted_per_need_idx', 'request_id', text("coalesce(need_category, '*'::text)"), postgresql_where="(status = 'ACCEPTED'::text)", unique=True),
        Index('repair_proposals_request_idx', 'request_id', 'rank'),
        {'schema': 'repairs'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    product_sku: Mapped[str] = mapped_column(Text, nullable=False)
    product_name: Mapped[str] = mapped_column(Text, nullable=False)
    unit_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    need_category: Mapped[Optional[str]] = mapped_column(Text)
    unit_ids: Mapped[Optional[list[uuid.UUID]]] = mapped_column(ARRAY(Uuid()))
    unit_serial: Mapped[str] = mapped_column(Text, nullable=False)
    warehouse_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    grade: Mapped[str] = mapped_column(Text, nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    match_type: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    explanation: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'PROPOSED'::text"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    reservation_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    decided_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    request: Mapped['RepairRequests'] = relationship('RepairRequests', back_populates='repair_proposals')


class Repairers(Base):
    __tablename__ = 'repairers'
    __table_args__ = (
        CheckConstraint("availability = ANY (ARRAY['AVAILABLE'::text, 'LIMITED'::text, 'UNAVAILABLE'::text])", name='repairers_availability_check'),
        CheckConstraint("categories <@ ARRAY['PUMP'::text, 'ELECTRONIC_BOARD'::text, 'MOTOR'::text, 'SENSOR'::text, 'ACCESSORY'::text]", name='repairers_categories_check'),
        CheckConstraint('cardinality(sectors) >= 1 AND cardinality(sectors) <= 8', name='repairers_sectors_check'),
        PrimaryKeyConstraint('id', name='repairers_pkey'),
        Index('repairers_name_idx', text('lower(name)'), unique=True),
        Index('repairers_search_idx', 'active', 'availability'),
        {'schema': 'repairs'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    country: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'FR'::text"))
    sectors: Mapped[list[str]] = mapped_column(ARRAY(Text()), nullable=False)
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text()), nullable=False, server_default=text("'{}'::text[]"))
    availability: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'AVAILABLE'::text"))
    max_open_jobs: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('5'))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    version: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    contact_name: Mapped[Optional[str]] = mapped_column(Text)
    email: Mapped[Optional[str]] = mapped_column(Text)
    phone: Mapped[Optional[str]] = mapped_column(Text)
    city: Mapped[Optional[str]] = mapped_column(Text)
    specialties: Mapped[Optional[str]] = mapped_column(Text)
    certifications: Mapped[Optional[str]] = mapped_column(Text)


class RepairAssignments(Base):
    __tablename__ = 'repair_assignments'
    __table_args__ = (
        CheckConstraint("status = ANY (ARRAY['CONTACTED'::text, 'ACCEPTED'::text, 'IN_PROGRESS'::text, 'COMPLETED'::text, 'DECLINED'::text, 'CANCELLED'::text])", name='repair_assignments_status_check'),
        ForeignKeyConstraint(['repairer_id'], ['repairs.repairers.id'], name='repair_assignments_repairer_id_fkey'),
        ForeignKeyConstraint(['request_id'], ['repairs.repair_requests.id'], name='repair_assignments_request_id_fkey'),
        PrimaryKeyConstraint('id', name='repair_assignments_pkey'),
        Index('repair_assignments_one_active_idx', 'request_id', unique=True, postgresql_where="(status = ANY (ARRAY['CONTACTED'::text, 'ACCEPTED'::text, 'IN_PROGRESS'::text]))"),
        Index('repair_assignments_repairer_idx', 'repairer_id', 'status'),
        Index('repair_assignments_request_idx', 'request_id', 'created_at'),
        {'schema': 'repairs'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    repairer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    repairer_notified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    note: Mapped[Optional[str]] = mapped_column(Text)
