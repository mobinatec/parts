"""Persist voice transcription diagnostics."""

from alembic import op
import sqlalchemy as sa

revision = "0022_voice_transcription_error"
down_revision = "0021_marketplace_store_logo"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "voice_part_requests",
        sa.Column("transcription_error", sa.Text(), nullable=True),
    )


def downgrade():
    op.drop_column("voice_part_requests", "transcription_error")
