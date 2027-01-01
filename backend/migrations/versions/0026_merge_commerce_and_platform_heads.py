"""Merge commerce pricing/moderation and voice/admin migration branches.

Both branches are retained: this revision only joins their Alembic graph and
does not alter application data or schema.
"""
revision = "0026_merge_commerce_and_platform_heads"
down_revision = ("0023_commerce_moderation", "0025_chat_media_controls")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
