"""Add orchestration agent timestamps/dependencies, conflicting findings, and simulation experiments.

Revision ID: 0003_orchestration_and_sim
Revises: 0002_v2_schema_sync
Create Date: 2026-12-12
"""
from alembic import op
from app.core.database import ensure_schema_columns

revision = "0003_orchestration_and_sim"
down_revision = "0002_v2_schema_sync"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    ensure_schema_columns(bind)


def downgrade() -> None:
    # Non-destructive downgrade: preserve persisted forensic records
    pass
