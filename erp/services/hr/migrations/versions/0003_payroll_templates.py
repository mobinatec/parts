"""Create tenant-scoped payroll payslip templates."""
from alembic import op
import sqlalchemy as sa

revision = "0003_payroll_templates"
down_revision = "0002_dual_calendar_payroll"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "payroll_templates" not in inspector.get_table_names():
        op.create_table(
            "payroll_templates",
            sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
            sa.Column("tenant_id", sa.Uuid(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False, server_default="قالب پیش‌فرض"),
            sa.Column("config", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("tenant_id", name="uq_payroll_template_tenant"),
        )
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("payroll_templates")}
    if "ix_payroll_templates_tenant_id" not in indexes:
        op.create_index("ix_payroll_templates_tenant_id", "payroll_templates", ["tenant_id"])


def downgrade():
    raise RuntimeError("Payroll template data is tenant configuration; restore a verified database snapshot to roll back.")
