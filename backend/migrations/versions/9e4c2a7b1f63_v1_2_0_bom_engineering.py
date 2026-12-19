"""v1.2.0 BOM engineering: engineering metadata, DNP, sub-BOM references, templates

Revision ID: 9e4c2a7b1f63
Revises: d5f8a2c9e1b7
Create Date: 2026-12-18 23:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.core.types

# revision identifiers, used by Alembic.
revision: str = "9e4c2a7b1f63"
down_revision: str | Sequence[str] | None = "d5f8a2c9e1b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("boms", schema=None) as batch_op:
        batch_op.add_column(sa.Column("description", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "bom_type",
                sa.String(length=32),
                server_default="generic",
                nullable=False,
            )
        )
        batch_op.add_column(sa.Column("design_revision", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("pcb_revision", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("git_url", sa.String(length=2048), nullable=True))
        batch_op.add_column(sa.Column("eda_url", sa.String(length=2048), nullable=True))
        batch_op.add_column(sa.Column("doc_url", sa.String(length=2048), nullable=True))
        batch_op.add_column(sa.Column("maintainer_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("created_by", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column(
                "status",
                sa.String(length=16),
                server_default="active",
                nullable=False,
            )
        )
        batch_op.create_foreign_key(
            "fk_boms_maintainer_id_users",
            "users",
            ["maintainer_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_boms_created_by_users",
            "users",
            ["created_by"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_check_constraint(
            "ck_boms_type", "bom_type IN ('pcb', 'board', 'module', 'system', 'generic')"
        )
        batch_op.create_check_constraint(
            "ck_boms_status", "status IN ('active', 'archived')"
        )
        batch_op.create_index("ix_boms_maintainer_id", ["maintainer_id"], unique=False)
        batch_op.create_index("ix_boms_status", ["status"], unique=False)

    with op.batch_alter_table("bom_versions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("note", sa.String(length=1000), nullable=True))
        batch_op.add_column(
            sa.Column("previous_version_id", sa.String(length=36), nullable=True)
        )
        batch_op.add_column(sa.Column("design_revision", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("doc_url", sa.String(length=2048), nullable=True))
        batch_op.add_column(
            sa.Column("revision", sa.Integer(), server_default="1", nullable=False)
        )
        batch_op.create_foreign_key(
            "fk_bom_versions_previous_version_id_bom_versions",
            "bom_versions",
            ["previous_version_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_check_constraint("ck_bom_versions_revision", "revision >= 1")
        batch_op.create_index(
            "ix_bom_versions_previous_version_id",
            ["previous_version_id"],
            unique=False,
        )

    with op.batch_alter_table("bom_items", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("dnp", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(
            sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False)
        )
        batch_op.add_column(sa.Column("note", sa.String(length=2000), nullable=True))
        batch_op.add_column(sa.Column("raw_description", sa.String(length=1000), nullable=True))
        batch_op.add_column(sa.Column("source", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("line_no", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("origin_item_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("raw_supplier", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("raw_supplier_sku", sa.String(length=200), nullable=True))
        batch_op.add_column(
            sa.Column("child_bom_version_id", sa.String(length=36), nullable=True)
        )
        batch_op.add_column(sa.Column("child_snapshot_json", sa.JSON(), nullable=True))
        batch_op.create_foreign_key(
            "fk_bom_items_child_bom_version_id_bom_versions",
            "bom_versions",
            ["child_bom_version_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_index(
            "ix_bom_items_child_bom_version_id",
            ["child_bom_version_id"],
            unique=False,
        )
        batch_op.create_index(
            "ix_bom_items_origin_item_id",
            ["origin_item_id"],
            unique=False,
        )
        batch_op.create_check_constraint(
            "ck_bom_items_part_or_child",
            "part_id IS NULL OR child_bom_version_id IS NULL",
        )
        batch_op.create_check_constraint(
            "ck_bom_items_line_no", "line_no IS NULL OR line_no >= 0"
        )
    op.execute("UPDATE bom_items SET origin_item_id = id WHERE origin_item_id IS NULL")

    op.create_table(
        "import_templates",
        sa.Column("import_type", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("mapping_json", sa.JSON(), nullable=False),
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
            name=op.f("fk_import_templates_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_templates")),
        sa.UniqueConstraint("import_type", "name", name="uq_import_templates_type_name"),
    )
    op.create_index(
        "ix_import_templates_import_type",
        "import_templates",
        ["import_type"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_import_templates_import_type", table_name="import_templates")
    op.drop_table("import_templates")
    with op.batch_alter_table("bom_items", schema=None) as batch_op:
        batch_op.drop_constraint("ck_bom_items_line_no", type_="check")
        batch_op.drop_constraint("ck_bom_items_part_or_child", type_="check")
        batch_op.drop_index("ix_bom_items_origin_item_id")
        batch_op.drop_index("ix_bom_items_child_bom_version_id")
        batch_op.drop_constraint(
            "fk_bom_items_child_bom_version_id_bom_versions",
            type_="foreignkey",
        )
        batch_op.drop_column("child_snapshot_json")
        batch_op.drop_column("child_bom_version_id")
        batch_op.drop_column("raw_supplier_sku")
        batch_op.drop_column("raw_supplier")
        batch_op.drop_column("origin_item_id")
        batch_op.drop_column("line_no")
        batch_op.drop_column("source")
        batch_op.drop_column("raw_description")
        batch_op.drop_column("note")
        batch_op.drop_column("enabled")
        batch_op.drop_column("dnp")
    with op.batch_alter_table("bom_versions", schema=None) as batch_op:
        batch_op.drop_index("ix_bom_versions_previous_version_id")
        batch_op.drop_constraint("ck_bom_versions_revision", type_="check")
        batch_op.drop_constraint(
            "fk_bom_versions_previous_version_id_bom_versions",
            type_="foreignkey",
        )
        batch_op.drop_column("revision")
        batch_op.drop_column("doc_url")
        batch_op.drop_column("design_revision")
        batch_op.drop_column("previous_version_id")
        batch_op.drop_column("note")
    with op.batch_alter_table("boms", schema=None) as batch_op:
        batch_op.drop_index("ix_boms_status")
        batch_op.drop_index("ix_boms_maintainer_id")
        batch_op.drop_constraint("ck_boms_status", type_="check")
        batch_op.drop_constraint("ck_boms_type", type_="check")
        batch_op.drop_constraint("fk_boms_created_by_users", type_="foreignkey")
        batch_op.drop_constraint("fk_boms_maintainer_id_users", type_="foreignkey")
        batch_op.drop_column("status")
        batch_op.drop_column("created_by")
        batch_op.drop_column("maintainer_id")
        batch_op.drop_column("doc_url")
        batch_op.drop_column("eda_url")
        batch_op.drop_column("git_url")
        batch_op.drop_column("pcb_revision")
        batch_op.drop_column("design_revision")
        batch_op.drop_column("bom_type")
        batch_op.drop_column("description")
