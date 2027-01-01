"""Create tenant-scoped payroll payslip templates."""
from alembic import op
import sqlalchemy as sa

revision = "0003_payroll_templates"
down_revision = "0002_dual_calendar_payroll"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "payroll_templates",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False, server_default="قالب پیش‌فرض"),
        sa.Column("config", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", name="uq_payroll_template_tenant"),
    )
    op.create_index("ix_payroll_templates_tenant_id", "payroll_templates", ["tenant_id"])


def downgrade():
    op.drop_index("ix_payroll_templates_tenant_id", table_name="payroll_templates")
    op.drop_table("payroll_templates")
