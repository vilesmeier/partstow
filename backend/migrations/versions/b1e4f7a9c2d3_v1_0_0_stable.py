"""v1.0.0 stable: API tokens, external provenance, and query indexes

Revision ID: b1e4f7a9c2d3
Revises: f93d81d608cb
Create Date: 2026-12-18 12:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.core.types

# revision identifiers, used by Alembic.
revision: str = "b1e4f7a9c2d3"
down_revision: str | Sequence[str] | None = "f93d81d608cb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "api_tokens",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("token_prefix", sa.String(length=24), nullable=False),
        sa.Column("scopes_json", sa.JSON(), nullable=False),
        sa.Column("expires_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("last_used_at", app.core.types.UTCDateTime(), nullable=True),
        sa.Column("revoked_at", app.core.types.UTCDateTime(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_api_tokens_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_api_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_api_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_api_tokens_token_hash")),
    )
    with op.batch_alter_table("api_tokens", schema=None) as batch_op:
        batch_op.create_index("ix_api_tokens_user_id", ["user_id"], unique=False)
        batch_op.create_index("ix_api_tokens_created_by", ["created_by"], unique=False)

    op.create_table(
        "external_data_records",
        sa.Column("part_id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("external_id", sa.String(length=200), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("queried_at", app.core.types.UTCDateTime(), nullable=False),
        sa.Column("applied_at", app.core.types.UTCDateTime(), nullable=False),
        sa.Column("applied_by", sa.String(length=36), nullable=True),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("applied_fields_json", sa.JSON(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["applied_by"],
            ["users.id"],
            name=op.f("fk_external_data_records_applied_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["part_id"],
            ["parts.id"],
            name=op.f("fk_external_data_records_part_id_parts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_external_data_records")),
    )
    with op.batch_alter_table("external_data_records", schema=None) as batch_op:
        batch_op.create_index(
            "ix_external_data_records_part_id", ["part_id"], unique=False
        )
        batch_op.create_index(
            "ix_external_data_records_provider_external_id",
            ["provider", "external_id"],
            unique=False,
        )

    # Query indexes for large inventories and movement history.
    op.create_index("ix_parts_status", "parts", ["status"], unique=False)
    op.create_index(
        "ix_stock_movements_occurred_at",
        "stock_movements",
        ["occurred_at"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_stock_movements_occurred_at", table_name="stock_movements")
    op.drop_index("ix_parts_status", table_name="parts")
    with op.batch_alter_table("external_data_records", schema=None) as batch_op:
        batch_op.drop_index("ix_external_data_records_provider_external_id")
        batch_op.drop_index("ix_external_data_records_part_id")
    op.drop_table("external_data_records")
    with op.batch_alter_table("api_tokens", schema=None) as batch_op:
        batch_op.drop_index("ix_api_tokens_created_by")
        batch_op.drop_index("ix_api_tokens_user_id")
    op.drop_table("api_tokens")
