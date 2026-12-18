"""v1.1.0 intelligence and connectivity: AI jobs/candidates and webhooks

Revision ID: d5f8a2c9e1b7
Revises: b1e4f7a9c2d3
Create Date: 2026-12-18 18:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.core.types

# revision identifiers, used by Alembic.
revision: str = "d5f8a2c9e1b7"
down_revision: str | Sequence[str] | None = "b1e4f7a9c2d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "ai_jobs",
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=160), nullable=True),
        sa.Column("task", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=36), nullable=True),
        sa.Column("part_id", sa.String(length=36), nullable=True),
        sa.Column("attachment_id", sa.String(length=36), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("input_json", sa.JSON(), nullable=True),
        sa.Column("result_json", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("usage_json", sa.JSON(), nullable=True),
        sa.Column("started_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("finished_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name=op.f("ck_ai_jobs_ck_ai_jobs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name=op.f("fk_ai_jobs_actor_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["attachment_id"],
            ["attachments.id"],
            name=op.f("fk_ai_jobs_attachment_id_attachments"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["part_id"],
            ["parts.id"],
            name=op.f("fk_ai_jobs_part_id_parts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_jobs")),
    )
    with op.batch_alter_table("ai_jobs", schema=None) as batch_op:
        batch_op.create_index("ix_ai_jobs_status_created", ["status", "created_at"], unique=False)
        batch_op.create_index("ix_ai_jobs_actor_created", ["actor_id", "created_at"], unique=False)
        batch_op.create_index("ix_ai_jobs_kind_created", ["kind", "created_at"], unique=False)

    op.create_table(
        "ai_extraction_candidates",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("part_id", sa.String(length=36), nullable=False),
        sa.Column("attachment_id", sa.String(length=36), nullable=True),
        sa.Column("parameter_definition_id", sa.String(length=36), nullable=True),
        sa.Column("parameter_key", sa.String(length=64), nullable=False),
        sa.Column("parameter_label", sa.String(length=200), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=True),
        sa.Column("min_value", sa.String(length=100), nullable=True),
        sa.Column("typ_value", sa.String(length=100), nullable=True),
        sa.Column("max_value", sa.String(length=100), nullable=True),
        sa.Column("raw_unit", sa.String(length=64), nullable=True),
        sa.Column("normalized_value", sa.String(length=100), nullable=True),
        sa.Column("normalized_unit", sa.String(length=32), nullable=True),
        sa.Column("value_kind", sa.String(length=16), nullable=False),
        sa.Column("conditions", sa.String(length=500), nullable=True),
        sa.Column("qualification", sa.String(length=32), nullable=True),
        sa.Column("device_variant", sa.String(length=200), nullable=True),
        sa.Column("variant_conflict", sa.Boolean(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("applied_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "value_kind IN ('single', 'min', 'typ', 'max')",
            name=op.f("ck_ai_extraction_candidates_ck_ai_extraction_candidates_value_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'applied')",
            name=op.f("ck_ai_extraction_candidates_ck_ai_extraction_candidates_status"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_ai_extraction_candidates_reviewed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["attachment_id"],
            ["attachments.id"],
            name=op.f("fk_ai_extraction_candidates_attachment_id_attachments"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ai_jobs.id"],
            name=op.f("fk_ai_extraction_candidates_job_id_ai_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parameter_definition_id"],
            ["parameter_definitions.id"],
            name=op.f("fk_ai_extraction_candidates_parameter_definition_id_parameter_definitions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["part_id"],
            ["parts.id"],
            name=op.f("fk_ai_extraction_candidates_part_id_parts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_extraction_candidates")),
    )
    with op.batch_alter_table("ai_extraction_candidates", schema=None) as batch_op:
        batch_op.create_index(
            "ix_ai_extraction_candidates_job_id", ["job_id"], unique=False
        )
        batch_op.create_index(
            "ix_ai_extraction_candidates_part_status", ["part_id", "status"], unique=False
        )

    op.create_table(
        "webhook_subscriptions",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("event_types_json", sa.JSON(), nullable=False),
        sa.Column("filter_json", sa.JSON(), nullable=False),
        sa.Column("secret_encrypted", sa.Text(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("retry_backoff_seconds", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "retry_backoff_seconds >= 0 AND retry_backoff_seconds <= 3600",
            name=op.f("ck_webhook_subscriptions_ck_webhook_subscriptions_backoff"),
        ),
        sa.CheckConstraint(
            "max_attempts >= 1 AND max_attempts <= 20",
            name=op.f("ck_webhook_subscriptions_ck_webhook_subscriptions_max_attempts"),
        ),
        sa.CheckConstraint(
            "timeout_seconds >= 1 AND timeout_seconds <= 60",
            name=op.f("ck_webhook_subscriptions_ck_webhook_subscriptions_timeout"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_webhook_subscriptions_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_subscriptions")),
        sa.UniqueConstraint("name", name=op.f("uq_webhook_subscriptions_name")),
    )
    with op.batch_alter_table("webhook_subscriptions", schema=None) as batch_op:
        batch_op.create_index(
            "ix_webhook_subscriptions_enabled", ["enabled"], unique=False
        )

    op.create_table(
        "webhook_events",
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("schema_version", sa.String(length=16), nullable=False),
        sa.Column("occurred_at", app.core.types.UTCDateTime(), nullable=False),
        sa.Column("object_type", sa.String(length=64), nullable=False),
        sa.Column("object_id", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_events")),
    )
    with op.batch_alter_table("webhook_events", schema=None) as batch_op:
        batch_op.create_index(
            "ix_webhook_events_type_occurred", ["event_type", "occurred_at"], unique=False
        )

    op.create_table(
        "webhook_deliveries",
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("subscription_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("last_status_code", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.String(length=1000), nullable=True),
        sa.Column("next_attempt_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("last_attempt_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("delivered_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("locked_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            app.core.types.UTCDateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name=op.f("ck_webhook_deliveries_ck_webhook_deliveries_attempt_count"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'success', 'failed')",
            name=op.f("ck_webhook_deliveries_ck_webhook_deliveries_status"),
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["webhook_events.id"],
            name=op.f("fk_webhook_deliveries_event_id_webhook_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["webhook_subscriptions.id"],
            name=op.f("fk_webhook_deliveries_subscription_id_webhook_subscriptions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_deliveries")),
        sa.UniqueConstraint(
            "event_id", "subscription_id", name="uq_webhook_delivery_event_sub"
        ),
    )
    with op.batch_alter_table("webhook_deliveries", schema=None) as batch_op:
        batch_op.create_index(
            "ix_webhook_deliveries_subscription_id", ["subscription_id"], unique=False
        )
        batch_op.create_index(
            "ix_webhook_deliveries_status_next",
            ["status", "next_attempt_at"],
            unique=False,
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("webhook_deliveries", schema=None) as batch_op:
        batch_op.drop_index("ix_webhook_deliveries_status_next")
        batch_op.drop_index("ix_webhook_deliveries_subscription_id")
    op.drop_table("webhook_deliveries")
    with op.batch_alter_table("webhook_events", schema=None) as batch_op:
        batch_op.drop_index("ix_webhook_events_type_occurred")
    op.drop_table("webhook_events")
    with op.batch_alter_table("webhook_subscriptions", schema=None) as batch_op:
        batch_op.drop_index("ix_webhook_subscriptions_enabled")
    op.drop_table("webhook_subscriptions")
    with op.batch_alter_table("ai_extraction_candidates", schema=None) as batch_op:
        batch_op.drop_index("ix_ai_extraction_candidates_part_status")
        batch_op.drop_index("ix_ai_extraction_candidates_job_id")
    op.drop_table("ai_extraction_candidates")
    with op.batch_alter_table("ai_jobs", schema=None) as batch_op:
        batch_op.drop_index("ix_ai_jobs_kind_created")
        batch_op.drop_index("ix_ai_jobs_actor_created")
        batch_op.drop_index("ix_ai_jobs_status_created")
    op.drop_table("ai_jobs")
