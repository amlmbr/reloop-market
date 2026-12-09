"""Modèles SQLAlchemy du schéma `assistant` (l'équivalent de entity/ côté Java).

Ils décrivent les tables créées par les migrations Alembic (../../alembic) ; tests/integration/db/test_python_models.py vérifie qu'ils
correspondent à la base réelle. Les dépôts (app/repositories) écrivent du SQL explicite, comme les services Java.
"""
from typing import Optional
import datetime
import uuid

from sqlalchemy import CHAR, BigInteger, Boolean, CheckConstraint, DateTime, ForeignKeyConstraint, Identity, Index, Integer, LargeBinary, PrimaryKeyConstraint, SmallInteger, Text, UniqueConstraint, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    pass


class AutomationRuns(Base):
    __tablename__ = 'automation_runs'
    __table_args__ = (
        CheckConstraint("automation = ANY (ARRAY['daily_report'::text, 'weekly_report'::text, 'low_stock_replenishment'::text])", name='automation_runs_automation_check'),
        CheckConstraint("state = ANY (ARRAY['running'::text, 'done'::text, 'partial'::text, 'failed'::text, 'skipped'::text])", name='automation_runs_state_check'),
        PrimaryKeyConstraint('id', name='automation_runs_pkey'),
        UniqueConstraint('automation', 'window_key', name='automation_runs_automation_window_key_key'),
        {'schema': 'assistant'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    automation: Mapped[str] = mapped_column(Text, nullable=False)
    window_key: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'running'::text"))
    started_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    detail: Mapped[Optional[dict]] = mapped_column(JSONB)
    finished_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))


class Conversations(Base):
    __tablename__ = 'conversations'
    __table_args__ = (
        CheckConstraint("audience = ANY (ARRAY['staff'::text, 'customer'::text])", name='conversations_audience_check'),
        CheckConstraint('length(btrim(owner_sub)) > 0', name='conversations_owner_sub_check'),
        CheckConstraint('title IS NULL OR length(title) <= 200', name='conversations_title_check'),
        PrimaryKeyConstraint('id', name='conversations_pkey'),
        Index('conversations_audience_idx', 'owner_sub', 'audience', 'updated_at'),
        Index('conversations_owner_idx', 'owner_sub', 'updated_at'),
        {'schema': 'assistant'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    owner_sub: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    audience: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'staff'::text"))
    title: Mapped[Optional[str]] = mapped_column(Text)

    messages: Mapped[list['Messages']] = relationship('Messages', back_populates='conversation')
    tasks: Mapped[list['Tasks']] = relationship('Tasks', back_populates='conversation')
    tool_calls: Mapped[list['ToolCalls']] = relationship('ToolCalls', back_populates='conversation')
    ui_actions: Mapped[list['UiActions']] = relationship('UiActions', back_populates='conversation')


class ProposalEvents(Base):
    __tablename__ = 'proposal_events'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='proposal_events_pkey'),
        Index('proposal_events_idx', 'proposal_id', 'id'),
        {'schema': 'assistant'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True, start=1, increment=1, minvalue=1, maxvalue=9223372036854775807, cycle=False, cache=1), primary_key=True, autoincrement=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    from_status: Mapped[Optional[str]] = mapped_column(Text)
    to_status: Mapped[Optional[str]] = mapped_column(Text)


class ProviderCalls(Base):
    __tablename__ = 'provider_calls'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='provider_calls_pkey'),
        Index('provider_calls_task_idx', 'task_id', 'id'),
        Index('provider_calls_time_idx', 'created_at'),
        {'schema': 'assistant'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True, start=1, increment=1, minvalue=1, maxvalue=9223372036854775807, cycle=False, cache=1), primary_key=True, autoincrement=True)
    purpose: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'chat'::text"))
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    task_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    correlation_id: Mapped[Optional[str]] = mapped_column(Text)
    model: Mapped[Optional[str]] = mapped_column(Text)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer)
    tokens_in: Mapped[Optional[int]] = mapped_column(Integer)
    tokens_out: Mapped[Optional[int]] = mapped_column(Integer)
    cached_tokens: Mapped[Optional[int]] = mapped_column(Integer)


class ProviderEvents(Base):
    __tablename__ = 'provider_events'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='provider_events_pkey'),
        {'schema': 'assistant'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True, start=1, increment=1, minvalue=1, maxvalue=9223372036854775807, cycle=False, cache=1), primary_key=True, autoincrement=True)
    to_provider: Mapped[str] = mapped_column(Text, nullable=False)
    cause: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    task_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    from_provider: Mapped[Optional[str]] = mapped_column(Text)


class PurchaseProposals(Base):
    __tablename__ = 'purchase_proposals'
    __table_args__ = (
        CheckConstraint("(status <> ALL (ARRAY['APPROVED'::text, 'EXECUTING'::text, 'COMPLETED'::text])) OR approved_hash IS NOT NULL AND approved_version IS NOT NULL AND approved_by IS NOT NULL", name='approved_requires_binding'),
        CheckConstraint('budget_cents >= 0', name='purchase_proposals_budget_cents_check'),
        CheckConstraint('decision_note IS NULL OR length(decision_note) <= 500', name='purchase_proposals_decision_note_check'),
        CheckConstraint('length(content_hash) = 64', name='purchase_proposals_content_hash_check'),
        CheckConstraint("status = ANY (ARRAY['DRAFT'::text, 'PENDING_APPROVAL'::text, 'APPROVED'::text, 'REJECTED'::text, 'EXECUTING'::text, 'COMPLETED'::text, 'FAILED'::text, 'EXPIRED'::text])", name='purchase_proposals_status_check'),
        CheckConstraint("supplier = 'SIMULATED'::text", name='purchase_proposals_supplier_check'),
        CheckConstraint('version >= 1', name='purchase_proposals_version_check'),
        PrimaryKeyConstraint('id', name='purchase_proposals_pkey'),
        UniqueConstraint('creation_key', name='purchase_proposals_creation_key_key'),
        UniqueConstraint('execution_key', name='purchase_proposals_execution_key_key'),
        Index('purchase_proposals_status_idx', 'status', 'created_at'),
        {'schema': 'assistant'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'DRAFT'::text"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    budget_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    plan: Mapped[dict] = mapped_column(JSONB, nullable=False)
    supplier: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'SIMULATED'::text"))
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    approved_by: Mapped[Optional[str]] = mapped_column(Text)
    approved_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    approved_version: Mapped[Optional[int]] = mapped_column(Integer)
    approved_hash: Mapped[Optional[str]] = mapped_column(Text)
    decision_note: Mapped[Optional[str]] = mapped_column(Text)
    creation_key: Mapped[Optional[str]] = mapped_column(Text)
    execution_key: Mapped[Optional[str]] = mapped_column(Text)
    executed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    execution_ref: Mapped[Optional[str]] = mapped_column(Text)
    source_task_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)


class ReceiptBatches(Base):
    __tablename__ = 'receipt_batches'
    __table_args__ = (
        CheckConstraint('length(btrim(receipt_ref)) >= 3 AND length(btrim(receipt_ref)) <= 80', name='receipt_batches_receipt_ref_check'),
        CheckConstraint("mode = ANY (ARRAY['review'::text, 'auto'::text])", name='receipt_batches_mode_check'),
        CheckConstraint("source_format = ANY (ARRAY['json'::text, 'csv'::text, 'xlsx'::text])", name='receipt_batches_source_format_check'),
        CheckConstraint("state = ANY (ARRAY['extracted'::text, 'validated'::text, 'applying'::text, 'applied'::text, 'partial'::text, 'rejected'::text, 'cancelled'::text])", name='receipt_batches_state_check'),
        PrimaryKeyConstraint('id', name='receipt_batches_pkey'),
        UniqueConstraint('receipt_ref', name='receipt_batches_receipt_ref_key'),
        {'schema': 'assistant'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    receipt_ref: Mapped[str] = mapped_column(Text, nullable=False)
    owner_sub: Mapped[str] = mapped_column(Text, nullable=False)
    source_format: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'extracted'::text"))
    mode: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'review'::text"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    source_name: Mapped[Optional[str]] = mapped_column(Text)
    policy_snapshot: Mapped[Optional[dict]] = mapped_column(JSONB)
    correlation_id: Mapped[Optional[str]] = mapped_column(Text)

    receipt_lines: Mapped[list['ReceiptLines']] = relationship('ReceiptLines', back_populates='batch')


class ReceiptPolicy(Base):
    __tablename__ = 'receipt_policy'
    __table_args__ = (
        CheckConstraint('id = 1', name='receipt_policy_id_check'),
        CheckConstraint('max_lines >= 1 AND max_lines <= 5000', name='receipt_policy_max_lines_check'),
        CheckConstraint('max_quantity_per_line >= 1 AND max_quantity_per_line <= 100000', name='receipt_policy_max_quantity_per_line_check'),
        CheckConstraint('max_total_quantity >= 1 AND max_total_quantity <= 1000000', name='receipt_policy_max_total_quantity_check'),
        PrimaryKeyConstraint('id', name='receipt_policy_pkey'),
        {'schema': 'assistant'}
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, server_default=text('1'))
    auto_apply_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    allowed_roles: Mapped[list[str]] = mapped_column(ARRAY(Text()), nullable=False, server_default=text("ARRAY['admin'::text]"))
    allowed_warehouses: Mapped[list[int]] = mapped_column(ARRAY(BigInteger()), nullable=False, server_default=text('ARRAY[]::bigint[]'))
    allowed_formats: Mapped[list[str]] = mapped_column(ARRAY(Text()), nullable=False, server_default=text("ARRAY['json'::text, 'csv'::text]"))
    max_lines: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('200'))
    max_quantity_per_line: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('50'))
    max_total_quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('500'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_by: Mapped[Optional[str]] = mapped_column(Text)


class Reports(Base):
    __tablename__ = 'reports'
    __table_args__ = (
        CheckConstraint("kind = ANY (ARRAY['daily'::text, 'weekly'::text, 'on_demand'::text])", name='reports_kind_check'),
        CheckConstraint("trigger = ANY (ARRAY['user'::text, 'schedule'::text, 'event'::text])", name='reports_trigger_check'),
        PrimaryKeyConstraint('id', name='reports_pkey'),
        UniqueConstraint('owner_sub', 'kind', 'trigger', 'period_start', 'period_end', 'filters', name='reports_owner_sub_kind_trigger_period_start_period_end_filt_key'),
        Index('reports_owner_idx', 'owner_sub', 'generated_at'),
        {'schema': 'assistant'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    owner_sub: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    trigger: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'user'::text"))
    period_start: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    period_end: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    filters: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    sources: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    unavailable: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    generated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    correlation_id: Mapped[Optional[str]] = mapped_column(Text)

    report_files: Mapped[list['ReportFiles']] = relationship('ReportFiles', back_populates='report')


class UserPreferences(Base):
    __tablename__ = 'user_preferences'
    __table_args__ = (
        CheckConstraint("audience = ANY (ARRAY['staff'::text, 'customer'::text])", name='user_preferences_audience_check'),
        CheckConstraint("key = ANY (ARRAY['language'::text, 'report_period'::text, 'report_format'::text, 'detail_level'::text])", name='user_preferences_key_check'),
        CheckConstraint('length(value) <= 80', name='user_preferences_value_check'),
        PrimaryKeyConstraint('owner_sub', 'audience', 'key', name='user_preferences_pkey'),
        {'schema': 'assistant'}
    )

    owner_sub: Mapped[str] = mapped_column(Text, primary_key=True)
    audience: Mapped[str] = mapped_column(Text, primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))


class Messages(Base):
    __tablename__ = 'messages'
    __table_args__ = (
        CheckConstraint('length(content) <= 20000', name='messages_content_check'),
        CheckConstraint("role = ANY (ARRAY['user'::text, 'assistant'::text])", name='messages_role_check'),
        ForeignKeyConstraint(['conversation_id'], ['assistant.conversations.id'], ondelete='CASCADE', name='messages_conversation_id_fkey'),
        PrimaryKeyConstraint('id', name='messages_pkey'),
        Index('messages_conversation_idx', 'conversation_id', 'id'),
        {'schema': 'assistant'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True, start=1, increment=1, minvalue=1, maxvalue=9223372036854775807, cycle=False, cache=1), primary_key=True, autoincrement=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    provider: Mapped[Optional[str]] = mapped_column(Text)
    model: Mapped[Optional[str]] = mapped_column(Text)
    task_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)

    conversation: Mapped['Conversations'] = relationship('Conversations', back_populates='messages')


class ReceiptLines(Base):
    __tablename__ = 'receipt_lines'
    __table_args__ = (
        CheckConstraint('attempts >= 0', name='receipt_lines_attempts_check'),
        CheckConstraint("status = ANY (ARRAY['extracted'::text, 'valid'::text, 'pending'::text, 'rejected'::text, 'duplicate'::text, 'applying'::text, 'applied'::text, 'failed'::text])", name='receipt_lines_status_check'),
        ForeignKeyConstraint(['batch_id'], ['assistant.receipt_batches.id'], ondelete='CASCADE', name='receipt_lines_batch_id_fkey'),
        PrimaryKeyConstraint('id', name='receipt_lines_pkey'),
        UniqueConstraint('batch_id', 'line_ref', name='receipt_lines_batch_id_line_ref_key'),
        UniqueConstraint('idempotency_key', name='receipt_lines_idempotency_key_key'),
        Index('receipt_lines_batch_idx', 'batch_id', 'line_no'),
        {'schema': 'assistant'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    batch_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    line_ref: Mapped[str] = mapped_column(Text, nullable=False)
    raw: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'extracted'::text"))
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    normalized: Mapped[Optional[dict]] = mapped_column(JSONB)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    effect: Mapped[Optional[dict]] = mapped_column(JSONB)
    applied_by: Mapped[Optional[str]] = mapped_column(Text)
    applied_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    last_attempt_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    batch: Mapped['ReceiptBatches'] = relationship('ReceiptBatches', back_populates='receipt_lines')


class ReportFiles(Base):
    __tablename__ = 'report_files'
    __table_args__ = (
        CheckConstraint("format = ANY (ARRAY['json'::text, 'csv'::text, 'md'::text, 'xlsx'::text])", name='report_files_format_check'),
        ForeignKeyConstraint(['report_id'], ['assistant.reports.id'], ondelete='CASCADE', name='report_files_report_id_fkey'),
        PrimaryKeyConstraint('report_id', 'format', name='report_files_pkey'),
        {'schema': 'assistant'}
    )

    report_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    format: Mapped[str] = mapped_column(Text, primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    verification: Mapped[Optional[str]] = mapped_column(Text)

    report: Mapped['Reports'] = relationship('Reports', back_populates='report_files')


class Tasks(Base):
    __tablename__ = 'tasks'
    __table_args__ = (
        CheckConstraint("audience = ANY (ARRAY['staff'::text, 'customer'::text])", name='tasks_audience_check'),
        CheckConstraint("state = ANY (ARRAY['queued'::text, 'running'::text, 'awaiting_approval'::text, 'done'::text, 'partial'::text, 'failed'::text, 'cancelled'::text, 'interrupted'::text])", name='tasks_state_check'),
        ForeignKeyConstraint(['conversation_id'], ['assistant.conversations.id'], ondelete='CASCADE', name='tasks_conversation_id_fkey'),
        PrimaryKeyConstraint('id', name='tasks_pkey'),
        Index('tasks_conversation_idx', 'conversation_id', 'created_at'),
        Index('tasks_state_idx', 'state', postgresql_where="(state = ANY (ARRAY['queued'::text, 'running'::text, 'awaiting_approval'::text, 'interrupted'::text]))"),
        {'schema': 'assistant'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_sub: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'queued'::text"))
    steps: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    audience: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'staff'::text"))
    step_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    resume_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    result: Mapped[Optional[dict]] = mapped_column(JSONB)
    error: Mapped[Optional[str]] = mapped_column(Text)
    correlation_id: Mapped[Optional[str]] = mapped_column(Text)
    limits: Mapped[Optional[dict]] = mapped_column(JSONB)

    conversation: Mapped['Conversations'] = relationship('Conversations', back_populates='tasks')
    tool_calls: Mapped[list['ToolCalls']] = relationship('ToolCalls', back_populates='task')
    ui_actions: Mapped[list['UiActions']] = relationship('UiActions', back_populates='task')


class ToolCalls(Base):
    __tablename__ = 'tool_calls'
    __table_args__ = (
        CheckConstraint('result_summary IS NULL OR length(result_summary) <= 2000', name='tool_calls_result_summary_check'),
        CheckConstraint("status = ANY (ARRAY['ok'::text, 'denied'::text, 'error'::text])", name='tool_calls_status_check'),
        ForeignKeyConstraint(['conversation_id'], ['assistant.conversations.id'], ondelete='CASCADE', name='tool_calls_conversation_id_fkey'),
        ForeignKeyConstraint(['task_id'], ['assistant.tasks.id'], ondelete='CASCADE', name='tool_calls_task_id_fkey'),
        PrimaryKeyConstraint('id', name='tool_calls_pkey'),
        {'schema': 'assistant'}
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True, start=1, increment=1, minvalue=1, maxvalue=9223372036854775807, cycle=False, cache=1), primary_key=True, autoincrement=True)
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    args: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    source: Mapped[Optional[dict]] = mapped_column(JSONB)
    result_summary: Mapped[Optional[str]] = mapped_column(Text)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer)
    correlation_id: Mapped[Optional[str]] = mapped_column(Text)
    idempotency_key: Mapped[Optional[str]] = mapped_column(Text)

    conversation: Mapped['Conversations'] = relationship('Conversations', back_populates='tool_calls')
    task: Mapped['Tasks'] = relationship('Tasks', back_populates='tool_calls')


class UiActions(Base):
    __tablename__ = 'ui_actions'
    __table_args__ = (
        CheckConstraint('ack_detail IS NULL OR length(ack_detail) <= 500', name='ui_actions_ack_detail_check'),
        CheckConstraint("state = ANY (ARRAY['proposed'::text, 'authorized'::text, 'sent'::text, 'executed'::text, 'failed'::text, 'cancelled'::text])", name='ui_actions_state_check'),
        CheckConstraint("type = ANY (ARRAY['navigate'::text, 'apply_filters'::text, 'open_detail'::text, 'prefill_draft'::text, 'highlight_section'::text])", name='ui_actions_type_check'),
        ForeignKeyConstraint(['conversation_id'], ['assistant.conversations.id'], ondelete='CASCADE', name='ui_actions_conversation_id_fkey'),
        ForeignKeyConstraint(['task_id'], ['assistant.tasks.id'], ondelete='SET NULL', name='ui_actions_task_id_fkey'),
        PrimaryKeyConstraint('action_id', name='ui_actions_pkey'),
        UniqueConstraint('conversation_id', 'idempotency_key', name='ui_actions_conversation_id_idempotency_key_key'),
        Index('ui_actions_owner_idx', 'owner_sub', 'created_at'),
        {'schema': 'assistant'}
    )

    action_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_sub: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    route_id: Mapped[str] = mapped_column(Text, nullable=False)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'authorized'::text"))
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    task_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    acked_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    ack_detail: Mapped[Optional[str]] = mapped_column(Text)

    conversation: Mapped['Conversations'] = relationship('Conversations', back_populates='ui_actions')
    task: Mapped[Optional['Tasks']] = relationship('Tasks', back_populates='ui_actions')


class ChatSubmissions(Base):
    __tablename__ = 'chat_submissions'
    __table_args__ = (
        CheckConstraint("audience = ANY (ARRAY['staff'::text, 'customer'::text])", name='chat_submissions_audience_check'),
        ForeignKeyConstraint(['task_id'], ['assistant.tasks.id'], ondelete='CASCADE', name='chat_submissions_task_id_fkey'),
        PrimaryKeyConstraint('owner_sub', 'audience', 'idem_key', name='chat_submissions_pkey'),
        Index('chat_submissions_expires_idx', 'expires_at'),
        {'schema': 'assistant'}
    )

    owner_sub: Mapped[str] = mapped_column(Text, primary_key=True)
    audience: Mapped[str] = mapped_column(Text, primary_key=True)
    idem_key: Mapped[str] = mapped_column(Text, primary_key=True)
    request_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    task_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("(now() + '24:00:00'::interval)"))
