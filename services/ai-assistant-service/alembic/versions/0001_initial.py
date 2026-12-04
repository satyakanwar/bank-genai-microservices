"""initial ai_db schema: audit, model calls, guardrails, escalations, chat history, ingestion registry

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


def _ts():
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "ai_audit_logs",
        sa.Column("id", sa.Integer, primary_key=True), _ts(),
        sa.Column("user_id", sa.Integer, nullable=True),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column("endpoint", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("masked_question", sa.Text, nullable=False),
        sa.Column("prompt_versions", sa.JSON),
        sa.Column("model_deployment", sa.String(100)),
        sa.Column("prompt_tokens", sa.Integer, server_default="0"),
        sa.Column("completion_tokens", sa.Integer, server_default="0"),
        sa.Column("total_tokens", sa.Integer, server_default="0"),
        sa.Column("retrieved_sources", sa.JSON),
        sa.Column("guardrail_outcome", sa.JSON),
        sa.Column("tool_calls", sa.JSON),
        sa.Column("latency_ms", sa.Integer, server_default="0"),
        sa.Column("escalated", sa.Boolean, server_default=sa.false()),
    )
    for col in ("created_at", "user_id", "correlation_id", "status"):
        op.create_index(f"ix_ai_audit_logs_{col}", "ai_audit_logs", [col])

    op.create_table(
        "ai_model_calls",
        sa.Column("id", sa.Integer, primary_key=True), _ts(),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.Integer),
        sa.Column("call_type", sa.String(12), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("deployment", sa.String(100), nullable=False),
        sa.Column("prompt_tokens", sa.Integer, server_default="0"),
        sa.Column("completion_tokens", sa.Integer, server_default="0"),
        sa.Column("total_tokens", sa.Integer, server_default="0"),
        sa.Column("latency_ms", sa.Integer, server_default="0"),
        sa.Column("temperature", sa.Float), sa.Column("top_p", sa.Float), sa.Column("max_tokens", sa.Integer),
        sa.Column("finish_reason", sa.String(30)),
        sa.Column("outcome", sa.String(20), server_default="OK"),
        sa.Column("retries", sa.Integer, server_default="0"),
    )
    op.create_index("ix_ai_model_calls_created_at", "ai_model_calls", ["created_at"])
    op.create_index("ix_ai_model_calls_correlation_id", "ai_model_calls", ["correlation_id"])

    op.create_table(
        "ai_guardrail_events",
        sa.Column("id", sa.Integer, primary_key=True), _ts(),
        sa.Column("user_id", sa.Integer),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column("guardrail", sa.String(40), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("detail", sa.String(500), nullable=False),
        sa.Column("masked_input", sa.Text),
    )
    op.create_index("ix_ai_guardrail_events_created_at", "ai_guardrail_events", ["created_at"])
    op.create_index("ix_ai_guardrail_events_guardrail", "ai_guardrail_events", ["guardrail"])

    op.create_table(
        "ai_escalations",
        sa.Column("id", sa.Integer, primary_key=True), _ts(),
        sa.Column("user_id", sa.Integer),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(40), nullable=False),
        sa.Column("masked_question", sa.Text, nullable=False),
        sa.Column("status", sa.String(12), server_default="OPEN"),
    )
    op.create_index("ix_ai_escalations_user_id", "ai_escalations", ["user_id"])

    op.create_table(
        "ai_chat_messages",
        sa.Column("id", sa.Integer, primary_key=True), _ts(),
        sa.Column("user_id", sa.Integer, nullable=False),
        sa.Column("conversation_id", sa.String(64), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("meta", sa.JSON),
    )
    op.create_index("ix_ai_chat_messages_user_id", "ai_chat_messages", ["user_id"])
    op.create_index("ix_ai_chat_messages_conversation_id", "ai_chat_messages", ["conversation_id"])
    op.create_index("ix_ai_chat_messages_created_at", "ai_chat_messages", ["created_at"])

    op.create_table(
        "ai_ingested_documents",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("document_name", sa.String(200), nullable=False),
        sa.Column("blob_path", sa.String(300), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer, server_default="1"),
        sa.Column("chunk_count", sa.Integer, server_default="0"),
        sa.Column("page_count", sa.Integer, server_default="0"),
        sa.Column("chunk_size_tokens", sa.Integer, nullable=False),
        sa.Column("chunk_overlap_tokens", sa.Integer, nullable=False),
        sa.Column("embedding_tokens", sa.Integer, server_default="0"),
        sa.Column("status", sa.String(12), server_default="INGESTED"),
        sa.Column("message", sa.String(500)),
        sa.Column("ingested_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_ai_ingested_documents_document_name", "ai_ingested_documents", ["document_name"], unique=True)


def downgrade() -> None:
    for t in ("ai_ingested_documents", "ai_chat_messages", "ai_escalations", "ai_guardrail_events",
              "ai_model_calls", "ai_audit_logs"):
        op.drop_table(t)
