"""Ensure all v2 tables and columns exist when upgrading from v1 schemas.

Revision ID: 0002_v2_schema_sync
Revises: 0001_initial
Create Date: 2026-12-12
"""
from alembic import op
from app.core.database import ensure_schema_columns

revision = "0002_v2_schema_sync"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    ensure_schema_columns(bind)


def downgrade() -> None:
    # Non-destructive downgrade: preserve user investigation records
    pass
