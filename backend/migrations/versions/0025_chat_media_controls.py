"""Add configurable chat media, preferences and moderation settings."""
from alembic import op
import sqlalchemy as sa

revision = "0025_chat_media_controls"
down_revision = "0024_android_releases"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("messages", sa.Column("message_type", sa.String(12), nullable=False, server_default="text"))
    op.add_column("messages", sa.Column("media_url", sa.String(500), nullable=False, server_default=""))
    op.add_column("messages", sa.Column("edited_at", sa.DateTime(), nullable=True))
    op.add_column("messages", sa.Column("deleted_at", sa.DateTime(), nullable=True))
    op.create_table(
        "chat_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("max_image_bytes", sa.Integer(), nullable=False, server_default="5242880"),
        sa.Column("allow_edit", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("allow_delete", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("admin_review_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "chat_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, unique=True),
        sa.Column("background", sa.String(32), nullable=False, server_default="default"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_chat_preferences_user_id", "chat_preferences", ["user_id"])
    op.execute("INSERT INTO chat_settings (id, max_image_bytes, allow_edit, allow_delete, admin_review_enabled) VALUES (1, 5242880, false, false, false)")

def downgrade():
    op.drop_index("ix_chat_preferences_user_id", table_name="chat_preferences")
    op.drop_table("chat_preferences")
    op.drop_table("chat_settings")
    op.drop_column("messages", "deleted_at")
    op.drop_column("messages", "edited_at")
    op.drop_column("messages", "media_url")
    op.drop_column("messages", "message_type")
