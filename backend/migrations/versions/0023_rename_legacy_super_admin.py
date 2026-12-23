"""Rename the legacy mobina super-admin login and display name."""

from alembic import op
import sqlalchemy as sa

revision = "0023_rename_legacy_super_admin"
down_revision = "0022_voice_transcription_error"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    # The current authentication identifier is users.phone. Rename only the
    # specifically named legacy SUPER_ADMIN account; never touch other users.
    bind.execute(sa.text("""
        UPDATE users
        SET phone = CASE WHEN lower(phone) = 'mobina' THEN 'stator' ELSE phone END,
            full_name = 'stator'
        WHERE role = 'SUPER_ADMIN'
          AND (lower(phone) = 'mobina' OR lower(full_name) = 'mobina')
          AND (
            lower(phone) <> 'mobina'
            OR NOT EXISTS (SELECT 1 FROM users AS existing WHERE existing.phone = 'stator')
          )
    """))


def downgrade():
    bind = op.get_bind()
    bind.execute(sa.text("""
        UPDATE users
        SET phone = CASE WHEN lower(phone) = 'stator' THEN 'mobina' ELSE phone END,
            full_name = 'mobina'
        WHERE role = 'SUPER_ADMIN'
          AND (lower(phone) = 'stator' OR lower(full_name) = 'stator')
          AND (
            lower(phone) <> 'stator'
            OR NOT EXISTS (SELECT 1 FROM users AS existing WHERE existing.phone = 'mobina')
          )
    """))
