"""Add named administrator accounts and revocable browser sessions."""
from alembic import op
import sqlalchemy as sa
revision="0002_finance_admin_auth"
down_revision="0001_finance_core"
branch_labels=None
depends_on=None

def upgrade():
    op.create_table("finance_admin_users",
        sa.Column("id",sa.Integer(),primary_key=True,autoincrement=True),
        sa.Column("username",sa.String(80),nullable=False,unique=True),
        sa.Column("password_hash",sa.String(256),nullable=False),
        sa.Column("role",sa.String(32),nullable=False,server_default="ADMIN"),
        sa.Column("is_active",sa.Boolean(),nullable=False,server_default=sa.true()),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False))
    op.create_table("finance_admin_sessions",
        sa.Column("id",sa.Integer(),primary_key=True,autoincrement=True),
        sa.Column("user_id",sa.Integer(),sa.ForeignKey("finance_admin_users.id",ondelete="CASCADE"),nullable=False),
        sa.Column("token_hash",sa.String(64),nullable=False,unique=True),
        sa.Column("expires_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False))
    op.create_index("ix_finance_admin_sessions_user_id","finance_admin_sessions",["user_id"])

def downgrade():
    op.drop_index("ix_finance_admin_sessions_user_id",table_name="finance_admin_sessions")
    op.drop_table("finance_admin_sessions")
    op.drop_table("finance_admin_users")
