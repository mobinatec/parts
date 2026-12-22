"""Persist voice transcription diagnostics.

The voice request table is created by application metadata in some
installations but is absent from the historical Alembic baseline used by CI.
Create it when missing; preserve existing rows and table contents otherwise.
"""

from alembic import op
import sqlalchemy as sa


revision = "0022_voice_transcription_error"
down_revision = "0021_marketplace_store_logo"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("voice_part_requests"):
        op.create_table(
            "voice_part_requests",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tracking_code", sa.String(length=36), nullable=False),
            sa.Column("guest_id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=True),
            sa.Column("transcript", sa.Text(), nullable=False),
            sa.Column("vehicle", sa.String(length=200), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False),
            sa.Column("result_json", sa.Text(), nullable=False),
            sa.Column("audio_path", sa.String(length=1200), nullable=False),
            sa.Column("audio_mime", sa.String(length=100), nullable=False),
            sa.Column("audio_duration_ms", sa.Integer(), nullable=False),
            sa.Column("audio_expires_at", sa.DateTime(), nullable=True),
            sa.Column("transcription_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.UniqueConstraint("tracking_code"),
        )
        op.create_index("ix_voice_part_requests_tracking_code", "voice_part_requests", ["tracking_code"])
        op.create_index("ix_voice_part_requests_guest_id", "voice_part_requests", ["guest_id"])
        op.create_index("ix_voice_part_requests_user_id", "voice_part_requests", ["user_id"])
        op.create_index("ix_voice_part_requests_status", "voice_part_requests", ["status"])
        op.create_index("ix_voice_part_requests_audio_expires_at", "voice_part_requests", ["audio_expires_at"])
        op.create_index("ix_voice_part_requests_created_at", "voice_part_requests", ["created_at"])
    else:
        columns = {column["name"] for column in inspector.get_columns("voice_part_requests")}
        if "transcription_error" not in columns:
            op.add_column(
                "voice_part_requests",
                sa.Column("transcription_error", sa.Text(), nullable=True),
            )


def downgrade():
    # Keep the request table and its audio/archive records intact.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("voice_part_requests"):
        columns = {column["name"] for column in inspector.get_columns("voice_part_requests")}
        if "transcription_error" in columns:
            op.drop_column("voice_part_requests", "transcription_error")
