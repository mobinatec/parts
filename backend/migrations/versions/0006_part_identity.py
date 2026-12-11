from alembic import op
import sqlalchemy as sa

revision = "0006_part_identity"
down_revision = "0005_rebrand_statour"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("parts", sa.Column("manufacturer_country", sa.String(length=80), nullable=False, server_default=""))
    op.add_column("parts", sa.Column("authenticity_status", sa.String(length=40), nullable=False, server_default="UNKNOWN"))
    op.add_column("parts", sa.Column("technical_specs", sa.Text(), nullable=False, server_default=""))


def downgrade():
    op.drop_column("parts", "technical_specs")
    op.drop_column("parts", "authenticity_status")
    op.drop_column("parts", "manufacturer_country")
