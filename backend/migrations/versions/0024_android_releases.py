"""Persist Android release metadata in PostgreSQL."""

from alembic import op
import sqlalchemy as sa

revision = "0024_android_releases"
down_revision = "0023_rename_legacy_super_admin"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "android_releases",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("version_code", sa.Integer(), nullable=False, unique=True),
        sa.Column("release_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("filename", sa.String(length=255), nullable=False, unique=True),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_android_releases_version", "android_releases", ["version"])
    op.create_index("ix_android_releases_active", "android_releases", ["active"])


def downgrade():
    op.drop_index("ix_android_releases_active", table_name="android_releases")
    op.drop_index("ix_android_releases_version", table_name="android_releases")
    op.drop_table("android_releases")
