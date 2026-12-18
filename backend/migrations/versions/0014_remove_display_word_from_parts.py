"""Remove the display wording from all catalog product text fields.

Revision ID: 0014_remove_display_word_from_parts
Revises: 0013_part_price_on_request
"""
from alembic import op
import sqlalchemy as sa

revision = "0014_remove_display_word_from_parts"
down_revision = "0013_part_price_on_request"
branch_labels = None
depends_on = None

def upgrade():
    # Keep product records and commercial safeguards intact; only clean user-facing text.
    for column in ("name", "brand", "category", "warranty", "description", "technical_specs"):
        op.execute(sa.text(
            f"UPDATE parts SET {column} = "
            f"TRIM(REPLACE(REPLACE(REPLACE(COALESCE({column}, ''), 'نمایشی', ''), '  ', ' '), '؛  ', '؛ ')) "
            f"WHERE {column} LIKE '%نمایشی%'"
        ))

def downgrade():
    # The original wording cannot be reconstructed after cleanup.
    pass
