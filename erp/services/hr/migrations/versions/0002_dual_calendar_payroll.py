"""Persist exact Gregorian boundaries for Gregorian and Jalali payroll periods."""
from alembic import op
import sqlalchemy as sa

revision = "0002_dual_calendar_payroll"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "payroll_runs",
        sa.Column("calendar_system", sa.String(length=12), nullable=False, server_default="gregorian"),
    )
    op.add_column("payroll_runs", sa.Column("period_start", sa.Date(), nullable=True))
    op.add_column("payroll_runs", sa.Column("period_end", sa.Date(), nullable=True))
    op.alter_column(
        "payroll_runs",
        "period_key",
        existing_type=sa.String(length=7),
        type_=sa.String(length=8),
        existing_nullable=False,
    )
    op.execute(
        """
        UPDATE payroll_runs
        SET period_start = to_date(period_key || '-01', 'YYYY-MM-DD'),
            period_end = (to_date(period_key || '-01', 'YYYY-MM-DD') + interval '1 month')::date
        WHERE period_start IS NULL OR period_end IS NULL
        """
    )
    op.alter_column("payroll_runs", "period_start", nullable=False)
    op.alter_column("payroll_runs", "period_end", nullable=False)


def downgrade():
    raise RuntimeError(
        "Dual-calendar payroll periods are not safely reversible; restore a verified database snapshot."
    )
