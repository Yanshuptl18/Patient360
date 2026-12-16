"""initial_schema

Revision ID: d676e66d42c9
Revises: None
Create Date: 2026-11-02 10:56:59.840310

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd676e66d42c9'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create all base Patient360 tables idempotently for empty database initialization."""
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())

    if 'users' not in existing_tables:
        op.create_table(
            'users',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('email', sa.String(length=255), nullable=False),
            sa.Column('hashed_password', sa.String(length=255), nullable=False),
            sa.Column('full_name', sa.String(length=255), nullable=False),
            sa.Column('role', sa.String(length=50), nullable=False),
            sa.Column('is_active', sa.Boolean(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)
        op.create_index(op.f('ix_users_id'), 'users', ['id'], unique=False)
        op.create_index(op.f('ix_users_role'), 'users', ['role'], unique=False)

    if 'patients' not in existing_tables:
        op.create_table(
            'patients',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('mrn_synthetic', sa.String(length=64), nullable=False),
            sa.Column('first_name', sa.String(length=100), nullable=False),
            sa.Column('last_name', sa.String(length=100), nullable=False),
            sa.Column('date_of_birth', sa.Date(), nullable=False),
            sa.Column('gender', sa.String(length=20), nullable=False),
            sa.Column('primary_condition', sa.String(length=255), nullable=True),
            sa.Column('is_deleted', sa.Boolean(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_patients_id'), 'patients', ['id'], unique=False)
        op.create_index(op.f('ix_patients_mrn_synthetic'), 'patients', ['mrn_synthetic'], unique=True)

    if 'audit_logs' not in existing_tables:
        op.create_table(
            'audit_logs',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('user_id', sa.String(length=36), nullable=True),
            sa.Column('action', sa.String(length=100), nullable=False),
            sa.Column('resource_type', sa.String(length=50), nullable=False),
            sa.Column('resource_id', sa.String(length=100), nullable=True),
            sa.Column('patient_id', sa.String(length=36), nullable=True),
            sa.Column('ip_address', sa.String(length=45), nullable=True),
            sa.Column('user_agent', sa.Text(), nullable=True),
            sa.Column('status', sa.String(length=20), nullable=False),
            sa.Column('details_json', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_audit_logs_action'), 'audit_logs', ['action'], unique=False)
        op.create_index(op.f('ix_audit_logs_created_at'), 'audit_logs', ['created_at'], unique=False)
        op.create_index(op.f('ix_audit_logs_id'), 'audit_logs', ['id'], unique=False)
        op.create_index(op.f('ix_audit_logs_patient_id'), 'audit_logs', ['patient_id'], unique=False)
        op.create_index(op.f('ix_audit_logs_resource_type'), 'audit_logs', ['resource_type'], unique=False)
        op.create_index(op.f('ix_audit_logs_user_id'), 'audit_logs', ['user_id'], unique=False)

    if 'user_patient_permissions' not in existing_tables:
        op.create_table(
            'user_patient_permissions',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('user_id', sa.String(length=36), nullable=False),
            sa.Column('patient_id', sa.String(length=36), nullable=False),
            sa.Column('permission_level', sa.String(length=20), nullable=False),
            sa.Column('granted_at', sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('user_id', 'patient_id', name='uq_user_patient'),
        )
        op.create_index(op.f('ix_user_patient_permissions_id'), 'user_patient_permissions', ['id'], unique=False)
        op.create_index(op.f('ix_user_patient_permissions_patient_id'), 'user_patient_permissions', ['patient_id'], unique=False)
        op.create_index(op.f('ix_user_patient_permissions_user_id'), 'user_patient_permissions', ['user_id'], unique=False)

    if 'documents' not in existing_tables:
        op.create_table(
            'documents',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('patient_id', sa.String(length=36), nullable=True),
            sa.Column('title', sa.String(length=255), nullable=False),
            sa.Column('file_path', sa.String(length=512), nullable=False),
            sa.Column('file_hash_sha256', sa.String(length=64), nullable=False),
            sa.Column('file_size_bytes', sa.BigInteger(), nullable=False),
            sa.Column('mime_type', sa.String(length=100), nullable=False),
            sa.Column('doc_type', sa.String(length=50), nullable=False),
            sa.Column('doc_date', sa.Date(), nullable=True),
            sa.Column('ingestion_status', sa.String(length=30), nullable=False),
            sa.Column('error_message', sa.Text(), nullable=True),
            sa.Column('version', sa.Integer(), nullable=False),
            sa.Column('is_deleted', sa.Boolean(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_documents_doc_type'), 'documents', ['doc_type'], unique=False)
        op.create_index(op.f('ix_documents_file_hash_sha256'), 'documents', ['file_hash_sha256'], unique=False)
        op.create_index(op.f('ix_documents_id'), 'documents', ['id'], unique=False)
        op.create_index(op.f('ix_documents_ingestion_status'), 'documents', ['ingestion_status'], unique=False)
        op.create_index(op.f('ix_documents_patient_id'), 'documents', ['patient_id'], unique=False)

    if 'document_chunks' not in existing_tables:
        op.create_table(
            'document_chunks',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('document_id', sa.String(length=36), nullable=False),
            sa.Column('chunk_index', sa.Integer(), nullable=False),
            sa.Column('page_number', sa.Integer(), nullable=False),
            sa.Column('content', sa.Text(), nullable=False),
            sa.Column('raw_content', sa.Text(), nullable=False),
            sa.Column('token_count', sa.Integer(), nullable=False),
            sa.Column('metadata_json', sa.JSON(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('document_id', 'chunk_index', name='uq_doc_chunk_index'),
        )
        op.create_index(op.f('ix_document_chunks_chunk_index'), 'document_chunks', ['chunk_index'], unique=False)
        op.create_index(op.f('ix_document_chunks_document_id'), 'document_chunks', ['document_id'], unique=False)
        op.create_index(op.f('ix_document_chunks_id'), 'document_chunks', ['id'], unique=False)
        op.create_index(op.f('ix_document_chunks_page_number'), 'document_chunks', ['page_number'], unique=False)

    if 'clinical_events' not in existing_tables:
        op.create_table(
            'clinical_events',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('patient_id', sa.String(length=36), nullable=False),
            sa.Column('document_id', sa.String(length=36), nullable=False),
            sa.Column('chunk_id', sa.String(length=36), nullable=True),
            sa.Column('event_type', sa.String(length=50), nullable=False),
            sa.Column('event_date', sa.Date(), nullable=False),
            sa.Column('event_date_precision', sa.String(length=20), nullable=False),
            sa.Column('document_date', sa.Date(), nullable=True),
            sa.Column('description', sa.Text(), nullable=False),
            sa.Column('value_or_dosage', sa.String(length=255), nullable=True),
            sa.Column('clinical_status', sa.String(length=50), nullable=False),
            sa.Column('confidence_score', sa.Float(), nullable=False),
            sa.Column('contradiction_flag', sa.Boolean(), nullable=False),
            sa.Column('contradiction_details', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['chunk_id'], ['document_chunks.id'], ondelete='SET NULL'),
            sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('idx_events_contradiction', 'clinical_events', ['patient_id', 'contradiction_flag'], unique=False)
        op.create_index('idx_events_patient_date', 'clinical_events', ['patient_id', 'event_date'], unique=False)
        op.create_index(op.f('ix_clinical_events_document_id'), 'clinical_events', ['document_id'], unique=False)
        op.create_index(op.f('ix_clinical_events_patient_id'), 'clinical_events', ['patient_id'], unique=False)

    if 'research_studies' not in existing_tables:
        op.create_table(
            'research_studies',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('document_id', sa.String(length=36), nullable=False),
            sa.Column('pmid', sa.String(length=32), nullable=True),
            sa.Column('doi', sa.String(length=128), nullable=True),
            sa.Column('title', sa.Text(), nullable=False),
            sa.Column('authors', sa.Text(), nullable=True),
            sa.Column('publication_date', sa.Date(), nullable=True),
            sa.Column('study_design', sa.String(length=100), nullable=True),
            sa.Column('population_description', sa.Text(), nullable=True),
            sa.Column('sample_size', sa.Integer(), nullable=True),
            sa.Column('intervention', sa.Text(), nullable=True),
            sa.Column('primary_outcome', sa.Text(), nullable=True),
            sa.Column('limitations', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_research_studies_document_id'), 'research_studies', ['document_id'], unique=True)
        op.create_index(op.f('ix_research_studies_doi'), 'research_studies', ['doi'], unique=False)
        op.create_index(op.f('ix_research_studies_id'), 'research_studies', ['id'], unique=False)
        op.create_index(op.f('ix_research_studies_pmid'), 'research_studies', ['pmid'], unique=False)
        op.create_index(op.f('ix_research_studies_study_design'), 'research_studies', ['study_design'], unique=False)

    if 'evaluation_runs' not in existing_tables:
        op.create_table(
            'evaluation_runs',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('name', sa.String(length=255), nullable=False),
            sa.Column('git_commit', sa.String(length=64), nullable=False),
            sa.Column('mode', sa.String(length=32), nullable=False),
            sa.Column('total_items', sa.Integer(), nullable=False),
            sa.Column('passed_items', sa.Integer(), nullable=False),
            sa.Column('recall_at_5', sa.Float(), nullable=False),
            sa.Column('mrr', sa.Float(), nullable=False),
            sa.Column('faithfulness', sa.Float(), nullable=False),
            sa.Column('citation_precision', sa.Float(), nullable=False),
            sa.Column('abstention_accuracy', sa.Float(), nullable=False),
            sa.Column('p95_retrieval_latency_ms', sa.Float(), nullable=False),
            sa.Column('p95_e2e_latency_ms', sa.Float(), nullable=False),
            sa.Column('summary_metrics', sa.JSON(), nullable=False),
            sa.Column('item_results', sa.JSON(), nullable=False),
            sa.Column('created_by_id', sa.String(length=36), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_evaluation_runs_created_at'), 'evaluation_runs', ['created_at'], unique=False)
        op.create_index(op.f('ix_evaluation_runs_created_by_id'), 'evaluation_runs', ['created_by_id'], unique=False)
        op.create_index(op.f('ix_evaluation_runs_id'), 'evaluation_runs', ['id'], unique=False)
        op.create_index(op.f('ix_evaluation_runs_mode'), 'evaluation_runs', ['mode'], unique=False)


def downgrade() -> None:
    """Drop base tables in reverse dependency order if present."""
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())

    for table_name in (
        'evaluation_runs',
        'research_studies',
        'clinical_events',
        'document_chunks',
        'documents',
        'user_patient_permissions',
        'audit_logs',
        'patients',
        'users',
    ):
        if table_name in existing_tables:
            op.drop_table(table_name)
