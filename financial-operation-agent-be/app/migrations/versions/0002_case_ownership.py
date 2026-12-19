"""Case ownership, optimistic locking, exact amounts and disabled users (PR #3).

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("cases") as batch:
        batch.add_column(sa.Column("created_by", sa.String(160), nullable=True))
        batch.add_column(sa.Column("analysed_by", sa.String(160), nullable=True))
        batch.add_column(sa.Column("decided_by", sa.String(160), nullable=True))
        batch.add_column(sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
        batch.alter_column(
            "amount",
            existing_type=sa.Float(),
            type_=sa.Numeric(18, 2),
            existing_nullable=False,
            postgresql_using="round(amount::numeric, 2)",
        )
        batch.create_index("ix_cases_status", ["status"])
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    with op.batch_alter_table("audit_events") as batch:
        batch.alter_column("actor", existing_type=sa.String(100), type_=sa.String(160), existing_nullable=False)
        batch.create_index("ix_audit_events_case_id", ["case_id"])
    # Rows from the first version have no owner; attribute them to "legacy" so that
    # segregation-of-duties checks still see an author that is not a real user.
    op.execute("UPDATE cases SET created_by = 'legacy' WHERE created_by IS NULL")


def downgrade() -> None:
    with op.batch_alter_table("audit_events") as batch:
        batch.drop_index("ix_audit_events_case_id")
        batch.alter_column("actor", existing_type=sa.String(160), type_=sa.String(100), existing_nullable=False)
    with op.batch_alter_table("users") as batch:
        batch.drop_column("is_active")
    with op.batch_alter_table("cases") as batch:
        batch.drop_index("ix_cases_status")
        batch.alter_column("amount", existing_type=sa.Numeric(18, 2), type_=sa.Float(), existing_nullable=False)
        for column in ("version", "decided_by", "analysed_by", "created_by"):
            batch.drop_column(column)
