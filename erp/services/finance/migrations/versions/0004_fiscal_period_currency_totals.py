"""Add per-currency fiscal period close snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "0004_fiscal_period_currency_totals"
down_revision = "0003_fiscal_periods"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    period_columns = {column["name"] for column in sa.inspect(bind).get_columns("erp_fiscal_periods")}
    event_columns = {column["name"] for column in sa.inspect(bind).get_columns("erp_fiscal_period_events")}
    if "closed_totals_by_currency" not in period_columns:
        op.add_column(
            "erp_fiscal_periods",
            sa.Column("closed_totals_by_currency", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        )
    if "totals_by_currency" not in event_columns:
        op.add_column(
            "erp_fiscal_period_events",
            sa.Column("totals_by_currency", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        )


def downgrade():
    raise RuntimeError(
        "Fiscal period close snapshots are accounting audit data; restore a verified database snapshot to roll back."
    )
