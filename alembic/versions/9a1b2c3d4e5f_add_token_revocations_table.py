"""add_token_revocations_table

Revision ID: 9a1b2c3d4e5f
Revises: 81482697eea8
Create Date: 2026-12-16 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '9a1b2c3d4e5f'
down_revision: str | Sequence[str] | None = '81482697eea8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'token_revocations',
        sa.Column('jti', sa.String(length=36), nullable=False),
        sa.Column('subject', sa.String(length=36), nullable=False),
        sa.Column('token_type', sa.String(length=20), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('jti'),
    )
    op.create_index(
        op.f('ix_token_revocations_subject'),
        'token_revocations',
        ['subject'],
        unique=False,
    )
    op.create_index(
        op.f('ix_token_revocations_expires_at'),
        'token_revocations',
        ['expires_at'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_token_revocations_expires_at'), table_name='token_revocations')
    op.drop_index(op.f('ix_token_revocations_subject'), table_name='token_revocations')
    op.drop_table('token_revocations')
