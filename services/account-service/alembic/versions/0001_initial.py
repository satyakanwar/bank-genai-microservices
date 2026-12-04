"""initial account schema

Revision ID: 0001
Revises:
Create Date: 2026-12-04
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account_number", sa.String(20), nullable=False),
        sa.Column("owner_user_id", sa.Integer, nullable=False),
        sa.Column("customer_id", sa.Integer, nullable=False),
        sa.Column("account_type", sa.String(10), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("balance", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(10), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("balance >= 0", name="ck_accounts_non_negative"),
        sa.CheckConstraint("account_type IN ('SAVINGS','CURRENT')", name="ck_accounts_type"),
    )
    op.create_index("ix_accounts_account_number", "accounts", ["account_number"], unique=True)
    op.create_index("ix_accounts_owner_user_id", "accounts", ["owner_user_id"])
    op.create_table(
        "balance_movements",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("movement_type", sa.String(12), nullable=False),
        sa.Column("source_account_id", sa.Integer, sa.ForeignKey("accounts.id"), nullable=True),
        sa.Column("dest_account_id", sa.Integer, sa.ForeignKey("accounts.id"), nullable=True),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("source_balance_after", sa.Numeric(18, 2), nullable=True),
        sa.Column("dest_balance_after", sa.Numeric(18, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("amount > 0", name="ck_movements_positive"),
    )
    op.create_index("ix_balance_movements_idempotency_key", "balance_movements", ["idempotency_key"], unique=True)


def downgrade() -> None:
    op.drop_table("balance_movements")
    op.drop_table("accounts")
