"""Persist exact Gregorian boundaries for Gregorian and Jalali payroll periods."""
from alembic import op
from datetime import date, timedelta
import sqlalchemy as sa

revision = "0002_dual_calendar_payroll"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"]: column for column in sa.inspect(bind).get_columns("payroll_runs")}

    # The initial baseline uses current metadata on a brand-new database. In that
    # case these columns already exist; older deployed databases still need them.
    if "calendar_system" not in columns:
        op.add_column(
            "payroll_runs",
            sa.Column("calendar_system", sa.String(length=12), nullable=False, server_default="gregorian"),
        )
    if "period_start" not in columns:
        op.add_column("payroll_runs", sa.Column("period_start", sa.Date(), nullable=True))
    if "period_end" not in columns:
        op.add_column("payroll_runs", sa.Column("period_end", sa.Date(), nullable=True))

    period_key_column = columns.get("period_key")
    if period_key_column and getattr(period_key_column["type"], "length", None) == 7:
        op.alter_column(
            "payroll_runs",
            "period_key",
            existing_type=sa.String(length=7),
            type_=sa.String(length=8),
            existing_nullable=False,
        )

    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, period_key FROM payroll_runs WHERE period_start IS NULL OR period_end IS NULL")
    ).fetchall()
    for row in rows:
        start = date.fromisoformat(row.period_key + "-01")
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        connection.execute(
            sa.text("UPDATE payroll_runs SET period_start=:start, period_end=:end WHERE id=:id"),
            {"start": start, "end": end, "id": row.id},
        )
    if bind.dialect.name != "sqlite":
        op.alter_column("payroll_runs", "period_start", nullable=False)
        op.alter_column("payroll_runs", "period_end", nullable=False)


def downgrade():
    raise RuntimeError(
        "Dual-calendar payroll periods are not safely reversible; restore a verified database snapshot."
    )
