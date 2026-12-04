"""initial transaction schema with immutable ledger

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
        "transactions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("request_id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.Integer, nullable=False),
        sa.Column("txn_type", sa.String(12), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="PENDING"),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("source_account_id", sa.Integer, nullable=True),
        sa.Column("dest_account_id", sa.Integer, nullable=True),
        sa.Column("source_account_number", sa.String(20), nullable=True),
        sa.Column("dest_account_number", sa.String(20), nullable=True),
        sa.Column("description", sa.String(140), nullable=True),
        sa.Column("failure_reason", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_txn_positive"),
        sa.CheckConstraint("txn_type IN ('DEPOSIT','WITHDRAWAL','TRANSFER')", name="ck_txn_type"),
        sa.CheckConstraint("status IN ('PENDING','COMPLETED','FAILED')", name="ck_txn_status"),
    )
    op.create_index("ix_transactions_request_id", "transactions", ["request_id"], unique=True)
    op.create_index("ix_transactions_user_id", "transactions", ["user_id"])

    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("transaction_id", sa.Integer, sa.ForeignKey("transactions.id"), nullable=False),
        sa.Column("account_id", sa.Integer, nullable=False),
        sa.Column("account_number", sa.String(20), nullable=False),
        sa.Column("owner_user_id", sa.Integer, nullable=False),
        sa.Column("entry_type", sa.String(6), nullable=False),
        sa.Column("category", sa.String(14), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("balance_after", sa.Numeric(18, 2), nullable=False),
        sa.Column("counterparty_account_number", sa.String(20), nullable=True),
        sa.Column("description", sa.String(140), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("amount > 0", name="ck_ledger_positive"),
        sa.CheckConstraint("entry_type IN ('CREDIT','DEBIT')", name="ck_ledger_entry_type"),
    )
    op.create_index("ix_ledger_entries_transaction_id", "ledger_entries", ["transaction_id"])
    op.create_index("ix_ledger_entries_owner_user_id", "ledger_entries", ["owner_user_id"])
    op.create_index("ix_ledger_account_created", "ledger_entries", ["account_id", "created_at"])

    # Immutable ledger: block UPDATE and DELETE at the database level
    op.execute("""
        CREATE OR REPLACE FUNCTION ledger_immutable() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'ledger_entries is append-only (immutable ledger)';
        END; $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trg_ledger_immutable BEFORE UPDATE OR DELETE ON ledger_entries
        FOR EACH ROW EXECUTE FUNCTION ledger_immutable();
    """)

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("event_id", sa.String(64), nullable=False, unique=True),
        sa.Column("routing_key", sa.String(100), nullable=False),
        sa.Column("payload", sa.Text, nullable=False),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_outbox_events_published_at", "outbox_events", ["published_at"])


def downgrade() -> None:
    op.drop_table("outbox_events")
    op.execute("DROP TRIGGER IF EXISTS trg_ledger_immutable ON ledger_entries")
    op.execute("DROP FUNCTION IF EXISTS ledger_immutable()")
    op.drop_table("ledger_entries")
    op.drop_table("transactions")
