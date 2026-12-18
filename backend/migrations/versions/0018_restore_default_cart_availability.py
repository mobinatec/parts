"""Restore default cart availability for legacy products without an opt-out reason.

Revision ID: 0018_restore_default_cart_availability
Revises: 0017_part_cart_control
"""
from alembic import op
import sqlalchemy as sa

revision = "0018_restore_default_cart_availability"
down_revision = "0017_part_cart_control"
branch_labels = None
depends_on = None


def upgrade():
    # Admin-side disabling requires a customer-facing reason. Rows left disabled
    # without one are legacy/default data, not an intentional opt-out.
    op.execute(sa.text("""
        UPDATE parts
        SET cart_enabled = TRUE
        WHERE cart_enabled = FALSE
          AND TRIM(COALESCE(cart_disabled_reason, '')) = ''
    """))


def downgrade():
    # Intentionally a no-op: reverting this data repair would disable carts
    # again for products that had no explicit admin opt-out.
    pass
